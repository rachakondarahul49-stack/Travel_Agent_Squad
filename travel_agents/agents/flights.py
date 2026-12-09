"""Flight Search & Booking Agent. Owner: Sathwika (issue #1).

Job: find and rank flights for the route and date.

Reads: state.request (origin, destination, start_date), state.preferences.nonstop_only
Returns: AgentResult(data=list[FlightOption]), best value first

How: real flight APIs (Amadeus, Skyscanner) need paid or approved keys, so this
agent searches a simulated schedule built from real city coordinates: distance
sets duration and base fare, and the date (weekend, how far ahead) moves the
price. Results are stable for the same inputs. To use a real API later, replace
``search_schedule`` and keep ``rank``.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

from travel_agents.contracts import AgentResult, FlightOption, Status, TripState
from travel_agents.data.destinations import AIRLINES, CITIES, find_city
from travel_agents.util import seeded_rng

NAME = "flights"
TIME_VALUE_INR_PER_MIN = 3  # how much an extra minute of travel "costs" when ranking


def distance_km(a: str, b: str) -> float:
    ca, cb = CITIES[a], CITIES[b]
    la1, lo1, la2, lo2 = map(math.radians, (ca["lat"], ca["lon"], cb["lat"], cb["lon"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def search_schedule(origin: str, destination: str, day: date, today: date | None = None) -> list[FlightOption]:
    today = today or date.today()
    rng = seeded_rng("flights", origin, destination, day.isoformat())
    dist = distance_km(origin, destination)
    base_minutes = int(dist / 750 * 60) + 35
    base_fare = 2200 + dist * 3.8
    days_ahead = max((day - today).days, 0)
    demand = 1.0
    demand *= 1.6 if days_ahead < 7 else 1.25 if days_ahead < 21 else 1.0
    demand *= 1.15 if day.weekday() in (4, 5, 6) else 1.0

    options = []
    for airline, code in AIRLINES:
        for _ in range(rng.randint(1, 2)):
            stops = 0 if rng.random() < 0.7 else 1
            dep = datetime.combine(day, datetime.min.time()) + timedelta(minutes=rng.randrange(5 * 60, 22 * 60, 5))
            minutes = base_minutes + (rng.randint(80, 200) if stops else rng.randint(-5, 15))
            price = base_fare * demand * rng.uniform(0.85, 1.25) * (0.88 if stops else 1.0)
            if airline == "Air India":
                price *= 1.1
            options.append(FlightOption(
                airline=airline,
                flight_no=f"{code}-{rng.randint(100, 999)}",
                depart=dep.strftime("%Y-%m-%d %H:%M"),
                arrive=(dep + timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M"),
                price_inr=round(price / 10) * 10,
                stops=stops,
                duration_min=minutes,
            ))
    return options


def rank(options: list[FlightOption], nonstop_only: bool = False) -> list[FlightOption]:
    if nonstop_only and any(o.stops == 0 for o in options):
        options = [o for o in options if o.stops == 0]
    # Night departures (before 06:00 or after 22:00) are slightly less convenient.
    def score(o: FlightOption) -> float:
        hour = int(o.depart[11:13])
        return o.price_inr + TIME_VALUE_INR_PER_MIN * o.duration_min + (400 if hour < 6 or hour >= 22 else 0)
    return sorted(options, key=score)[:5]


def run(state: TripState) -> AgentResult:
    req = state.request
    origin, dest = find_city(req.origin), find_city(req.destination)
    missing = [n for n, c in ((req.origin, origin), (req.destination, dest)) if c is None]
    if missing:
        return AgentResult(agent=NAME, status=Status.ERROR,
                           errors=[f"No flight data for: {', '.join(missing)}. Supported: {', '.join(CITIES)}"])
    if origin == dest:
        return AgentResult(agent=NAME, data=[], errors=["Origin and destination are the same city"])
    options = rank(search_schedule(origin, dest, req.start_date), state.preferences.nonstop_only)
    return AgentResult(agent=NAME, data=options, is_mock=True)
