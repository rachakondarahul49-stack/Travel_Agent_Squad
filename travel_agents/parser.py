"""Orchestrator step 1: turn a chat message into a TripRequest.

Gemini extracts the fields (structured output). Without a key, a rule-based
parser handles common phrasings. Anything still missing is returned so the
chat can ask the user for it.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from pydantic import BaseModel

from travel_agents import llm
from travel_agents.contracts import TripRequest
from travel_agents.data.destinations import CITIES, find_city

ALIASES = ["bangalore", "bombay", "madras", "cochin", "banaras", "benares", "new delhi"]
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


class ParsedTrip(BaseModel):
    origin: str | None = None
    destination: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    travelers: int | None = None
    budget_inr: float | None = None
    days: int | None = None  # trip length when the message says "for 3 days" / "4 nights"


def _cities_in_order(text: str) -> list[tuple[int, str]]:
    found = []
    for name in list(CITIES) + ALIASES:
        for m in re.finditer(rf"\b{re.escape(name.lower())}\b", text):
            found.append((m.start(), find_city(name)))
    return sorted(found)


def _date_after(day: int, month: int, year: int | None, today: date) -> date | None:
    try:
        d = date(year or today.year, month, day)
    except ValueError:
        return None
    if year is None and d < today:
        d = d.replace(year=d.year + 1)
    return d


def _money(num: str, unit: str | None) -> float:
    v = float(num.replace(",", ""))
    unit = (unit or "").lower()
    if unit == "k":
        v *= 1_000
    elif unit.startswith("l"):
        v *= 100_000
    return v


def parse_rules(message: str, today: date | None = None) -> ParsedTrip:
    today = today or date.today()
    t = message.lower()
    p = ParsedTrip()

    for kw, words in re.findall(r"\b(from|to)\s+([a-z]+(?:\s+[a-z]+)?)", t):
        city = find_city(words) or find_city(words.split()[0])
        if city and kw == "from" and not p.origin:
            p.origin = city
        elif city and kw == "to" and not p.destination:
            p.destination = city
    cities = [c for _, c in _cities_in_order(t)]
    if not p.destination and not p.origin and len(cities) >= 2:
        p.origin, p.destination = cities[0], cities[1]
    elif not p.destination and cities:
        p.destination = next((c for c in cities if c != p.origin), None)
    elif not p.origin and len(cities) >= 2:
        p.origin = next((c for c in cities if c != p.destination), None)

    dates = [date.fromisoformat(x) for x in re.findall(r"\b(\d{4}-\d{2}-\d{2})\b", t)]
    for d, mon, y in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3})[a-z]*\.?(?:\s+(\d{4}))?", t):
        if mon in MONTHS and (x := _date_after(int(d), MONTHS[mon], int(y) if y else None, today)):
            dates.append(x)
    for mon, d, y in re.findall(r"\b([a-z]{3})[a-z]*\s+(\d{1,2})(?!\d)(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?", t):
        if mon in MONTHS and (x := _date_after(int(d), MONTHS[mon], int(y) if y else None, today)):
            dates.append(x)
    if "tomorrow" in t:
        dates.append(today + timedelta(days=1))
    if "next week" in t:
        dates.append(today + timedelta(days=7 - today.weekday()))
    dates = sorted(set(dates))
    if dates:
        p.start_date = dates[0]
        if len(dates) > 1:
            p.end_date = dates[-1]
    if m := re.search(r"\b(\d{1,2})\s*(days?|nights?)\b", t):
        n = int(m.group(1))
        p.days = n if m.group(2).startswith("day") else n + 1
        if p.start_date and not p.end_date:
            p.end_date = p.start_date + timedelta(days=n - 1 if m.group(2).startswith("day") else n)

    if m := re.search(r"\b(\d{1,2})\s*(people|persons|pax|travel+ers|adults|friends|of us|members)\b", t):
        p.travelers = int(m.group(1))
    elif m := re.search(r"\b(?:family|group|team|party) of (\d{1,2})\b", t):
        p.travelers = int(m.group(1))
    elif re.search(r"\b(couple|honeymoon|my wife|my husband|two of us)\b", t):
        p.travelers = 2
    elif re.search(r"\b(solo|alone|just me|myself)\b", t):
        p.travelers = 1

    if m := re.search(r"(?:budget|under|within|max|upto|up to)\D{0,12}?(\d[\d,]*(?:\.\d+)?)\s*(k|l|lakh|lakhs)?\b", t):
        p.budget_inr = _money(m.group(1), m.group(2))
    elif m := re.search(r"(?:rs\.?|₹|inr)\s*(\d[\d,]*(?:\.\d+)?)\s*(k|l|lakh|lakhs)?\b", t):
        p.budget_inr = _money(m.group(1), m.group(2))
    return p


def parse_message(message: str, today: date | None = None, known: ParsedTrip | None = None) -> tuple[TripRequest | None, list[str], ParsedTrip]:
    """Returns (request or None, missing field names, merged partial).

    ``known`` holds what earlier turns of the chat already settled: a half-filled
    trip, or a whole plan the user is now changing ("make it 3 days"). Fields the
    message does not mention are kept from ``known``.
    """
    today = today or date.today()
    context = ""
    if known and any(getattr(known, k) is not None for k in ParsedTrip.model_fields):
        context = ("The current trip is " + known.model_dump_json(exclude_none=True)
                   + ". The message may change only part of it. Return only the fields the message itself states.\n")
    rules_only = parse_rules(message, today)
    if message.isascii() and all(getattr(rules_only, f) for f in ("origin", "destination", "start_date")) and not known:
        ai = None  # a complete, plain-English request: the rules parser is enough, skip a Gemini round trip
    else:
        ai = llm.generate_json(
        f"Today is {today.isoformat()}. {context}Extract the trip details from: {message}",
        ParsedTrip,
        system="Extract trip fields. Use null for anything not stated. Dates must be in the future. "
               "Cities must be Indian city names. budget_inr is the total trip budget in rupees. "
               "days is the trip length in days when the message gives one.",
        )
    parsed = ai or rules_only
    if ai:  # fill gaps in the AI answer with the rules
        rules = rules_only
        parsed = ParsedTrip(**{k: getattr(ai, k) if getattr(ai, k) is not None else getattr(rules, k) for k in ParsedTrip.model_fields})
    said = parsed  # what this message alone states
    if known:  # earlier turns of the same chat
        parsed = ParsedTrip(**{k: getattr(parsed, k) if getattr(parsed, k) is not None else getattr(known, k) for k in ParsedTrip.model_fields})
        if said.end_date is None and parsed.start_date:
            # A new length ("3 days") or a new start date: work the end date out again,
            # keeping the old trip length when the message gives none.
            if said.days:
                parsed.end_date = None
            elif said.start_date and known.start_date and known.end_date:
                parsed.end_date = parsed.start_date + (known.end_date - known.start_date)
    if parsed.days and parsed.start_date and (said.days or parsed.end_date is None):
        parsed.end_date = parsed.start_date + timedelta(days=max(parsed.days, 1) - 1)

    if parsed.origin:
        parsed.origin = find_city(parsed.origin) or parsed.origin
    if parsed.destination:
        parsed.destination = find_city(parsed.destination) or parsed.destination
    if parsed.start_date and not parsed.end_date:
        parsed.end_date = parsed.start_date + timedelta(days=2)

    missing = [f for f in ("origin", "destination", "start_date") if getattr(parsed, f) is None]
    if missing:
        return None, missing, parsed
    try:
        req = TripRequest(origin=parsed.origin, destination=parsed.destination, start_date=parsed.start_date,
                          end_date=parsed.end_date, travelers=parsed.travelers or 1,
                          budget_inr=parsed.budget_inr, raw_message=message)
    except ValueError as exc:
        return None, [str(exc)], parsed
    return req, [], parsed
