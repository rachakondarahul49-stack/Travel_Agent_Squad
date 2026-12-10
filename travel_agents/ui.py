"""Gradio front end: theme, layout and the HTML trip dashboard.

The REST API lives in app.py. This module only turns the output of
``service.plan`` / ``service.chat`` / ``service.decide`` into something
pleasant to look at, so the agents and the API stay untouched.

* ``render_*`` functions are pure (dict in, HTML string out) and unit tested.
* ``build_demo`` wires them into a Gradio Blocks app.
"""
from __future__ import annotations

import logging
import queue
import threading
import uuid
from datetime import date, timedelta
from html import escape
from typing import Any

import gradio as gr

from travel_agents import i18n, llm
from travel_agents.i18n import L, T
from travel_agents.contracts import TripRequest
from travel_agents.data.destinations import CITIES
from travel_agents.service import chat, decide, pick, plan

log = logging.getLogger(__name__)

EXAMPLES = [
    "Plan a relaxed veg trip from Hyderabad to Goa on 10 Jan for 3 days, 2 people, budget 40k",
    "Mumbai to Udaipur on 5 Feb for 3 days, couple, budget 50k, love history and lakes",
    "Bengaluru to Jaipur on 14 Mar for 4 days, family of 4, packed schedule, budget 90k",
    "Delhi to Varanasi on 20 Feb for 2 days, solo, temples and food, non-stop flights only",
    "Chennai to Bengaluru on 6 Mar for 2 days, 3 friends, budget 15k, by train",
]

AGENT_LABELS = {
    "preferences": ("Preferences", "🧭"),
    "flights": ("Flights", "✈️"),
    "transport": ("Train & bus compare", "🚆"),
    "hotels": ("Hotels", "🏨"),
    "weather": ("Weather & local info", "🌤️"),
    "itinerary": ("Itinerary (RAG)", "🗺️"),
    "budget": ("Budget", "💰"),
}
MODE_LABELS = {"flight": ("Flight", "✈️"), "train": ("Train", "🚆"), "bus": ("Bus", "🚌")}
ALERT_ICONS = {"weather": "🌤️", "visa": "🛂", "safety": "🛟", "food": "🍛"}

STATUS_BADGES = {
    "READY": ("Ready to plan", "neutral"),
    "PLANNING": ("Agents working", "info"),
    "NEEDS_INFO": ("Need a few details", "info"),
    "AWAITING_APPROVAL": ("Awaiting your approval", "warn"),
    "BOOKED": ("Booked", "ok"),
    "REJECTED": ("Booking cancelled", "neutral"),
    "COMPLETED": ("Plan ready", "ok"),
    "ERROR": ("Something went wrong", "bad"),
}


# --------------------------------------------------------------------------
# Pure HTML renderers
# --------------------------------------------------------------------------
def _e(value: Any) -> str:
    return escape(str(value), quote=True)


def _inr(value: float | int | None) -> str:
    return "—" if value is None else f"₹{value:,.0f}"


def _duration(minutes: int) -> str:
    return f"{minutes // 60}h {minutes % 60:02d}m"


def _data(results: dict, name: str) -> Any:
    r = results.get(name) or {}
    return None if r.get("status") == "error" else r.get("data")


def render_status(status: str, language: str | None = None, detail: str = "") -> str:
    label, tone = STATUS_BADGES.get(status, (status.replace("_", " ").title(), "neutral"))
    label = L(label, language) + (f" · {detail}" if detail else "")
    if status == "PLANNING":  # a small train running along a track while the agents work
        return (f'<div class="tas-status tas-{tone}" role="status"><span class="tas-run" aria-hidden="true">'
                f'<i></i></span>{_e(label)}</div>')
    return f'<div class="tas-status tas-{tone}" role="status"><span class="tas-dot"></span>{_e(label)}</div>'


def render_empty(language: str | None = None) -> str:
    with i18n.use(language or i18n.current()):
        steps = "".join(
            f'<li class="tas-step"><span>{icon}</span>{_e(L(label))}</li>' for label, icon in AGENT_LABELS.values()
        )
        return f"""
<div class="tas-empty">
  <div class="tas-empty-text">
    <h3>{_e(L("Your trip plan will appear here"))}</h3>
    <p>{_e(L("Describe a trip in the chat or fill in the form. Seven agents work on it in turn, then the plan stops and waits for you before anything is booked."))}</p>
  </div>
  <ol class="tas-steps">{steps}<li class="tas-step tas-step-hitl"><span>✅</span>{_e(L("You approve"))}</li></ol>
</div>"""


def render_message(title: str, body: str, tone: str = "info") -> str:
    return f'<div class="tas-card tas-note tas-{tone}"><b>{_e(title)}</b><p>{_e(body)}</p></div>'


def _summary(req: dict, budget: dict | None) -> str:
    start, end = date.fromisoformat(str(req["start_date"])), date.fromisoformat(str(req["end_date"]))
    days = (end - start).days + 1
    trav = int(req.get("travelers") or 1)
    total = _inr(budget["total_inr"]) if budget else "—"
    cap = ""
    if budget and budget.get("budget_inr"):
        cap = f'<span class="tas-sub">{_e(L("of {x} budget", x=_inr(budget["budget_inr"])))}</span>'
    return f"""
<div class="tas-hero-card">
  <div class="tas-route" aria-label="From {_e(req["origin"])} to {_e(req["destination"])}">
    <div class="tas-board"><span class="tas-city">{_e(req["origin"])}</span></div>
    <div class="tas-track" aria-hidden="true"><span>{_e(MODE_LABELS.get((budget or {}).get("transport_mode"), ("", "✈️"))[1])}</span></div>
    <div class="tas-board"><span class="tas-city">{_e(req["destination"])}</span></div>
  </div>
  <div class="tas-facts">
    <div><span class="tas-sub">{L("Dates")}</span><b>{start:%d %b} – {end:%d %b %Y}</b></div>
    <div><span class="tas-sub">{L("Length")}</span><b>{L("{n} days" if days != 1 else "{n} day", n=days)}</b></div>
    <div><span class="tas-sub">{L("Travelers")}</span><b>{trav}</b></div>
    <div><span class="tas-sub">{L("Estimated total")}</span><b>{total}</b>{cap}</div>
  </div>
</div>"""


def _flights(flights: list[dict] | None, travelers: int) -> str:
    if not flights:
        return render_message(L("Flights"), L("No flight options were found for this route."), "bad")
    best, rest = flights[0], flights[1:4]
    stops = L("Non-stop") if best.get("stops", 0) == 0 else L("{n} stop", n=best["stops"])
    alts = "".join(
        f'<li><span>{_e(f["airline"])} {_e(f["flight_no"])}</span><span>{_e(f["depart"][11:])} · '
        f'{_duration(f.get("duration_min", 0))}</span><b>{_inr(f["price_inr"])}</b></li>'
        for f in rest
    )
    return f"""
<div class="tas-card">
  <div class="tas-card-head"><span>✈️ {L("Flight")}</span><span class="tas-pill">{L("Best pick")}</span></div>
  <div class="tas-big">{_e(best["airline"])} <span class="tas-muted">{_e(best["flight_no"])}</span></div>
  <div class="tas-times">
    <div><b>{_e(best["depart"][11:])}</b><span class="tas-sub">{_e(best["depart"][:10])}</span></div>
    <div class="tas-line"><span>{_duration(best.get("duration_min", 0))} · {stops}</span></div>
    <div><b>{_e(best["arrive"][11:])}</b><span class="tas-sub">{_e(best["arrive"][:10])}</span></div>
  </div>
  <div class="tas-price">{_inr(best["price_inr"])} <span class="tas-sub">{L("per person, one way · {n} traveler(s)", n=travelers)}</span></div>
  {f'<details><summary>{L("Other options")}</summary><ul class="tas-list">{alts}</ul></details>' if alts else ""}
</div>"""


def _option_title(o: dict) -> str:
    if o["mode"] == "train":
        return f'{_e(o["service_name"])} <span class="tas-muted">{_e(o["service_no"])}</span>'
    if o["mode"] == "bus":
        return f'{_e(o["operator"])} <span class="tas-muted">{_e(o["service_no"])}</span>'
    return f'{_e(o["operator"])} <span class="tas-muted">{_e(o["service_no"])}</span>'


def _option_detail(o: dict) -> str:
    if o["mode"] == "flight":
        return f'{_e(o.get("service_name") or "")} · {_e(o.get("travel_class") or "Economy")}'
    if o["mode"] == "bus":
        return f'{_e(o.get("service_name") or "")} · {_e(o.get("travel_class") or "")}'
    return _e(o.get("travel_class") or "")


def _short_date(stamp: str) -> str:
    return f"{date.fromisoformat(stamp[:10]):%a %d %b}"


PICK_JS = ("const i=document.querySelector('#tas-pick-input textarea, #tas-pick-input input');"
           "i.value=this.dataset.pick;i.dispatchEvent(new Event('input',{bubbles:true}));"
           "setTimeout(()=>document.querySelector('#tas-pick-btn').click(),80);")


def _pick_button(o: dict) -> str:
    """A button that switches the plan to this option (handled by the hidden pick trigger in build_demo)."""
    code = "".join(c for c in str(o.get("service_no", "")) if c.isalnum() or c == "-")
    return (f'<button type="button" class="tas-pick" data-pick="{_e(code)}" onclick="{PICK_JS}" '
            f'title="{_e(L("Plan with this option instead"))}">{_e(L("Pick"))}</button>')


def _hotel_pick_button(h: dict) -> str:
    return (f'<button type="button" class="tas-pick" data-pick="{_e("hotel:" + str(h.get("name", "")))}" '
            f'onclick="{PICK_JS}" title="{_e(L("Plan with this option instead"))}">{_e(L("Pick"))}</button>')


def _transport(options: list[dict] | None, travelers: int, pickable: bool = False) -> str:
    """Best way to travel (flight, train or bus) plus a side-by-side comparison of the modes."""
    if not options:
        return render_message(L("Getting there"), L("No flights, trains or buses were found for this route."), "bad")
    best = options[0]
    label, icon = MODE_LABELS.get(best["mode"], ("Travel", "🧭"))
    label = L(label)
    user_pick = "Your pick" in (best.get("highlights") or [])
    notes = [h for h in best.get("highlights") or [] if h not in ("Recommended", "Your pick")]
    avail = best.get("availability") or ""
    chip = ""
    if best["mode"] == "train" and avail:
        tone = "ok" if avail.startswith("AVAILABLE") else "bad" if avail.startswith("WL") else "warn"
        chip = f' <span class="tas-chip tas-{tone}">{_e(avail)}</span>'
    picks = {}
    for o in options:
        picks.setdefault(o["mode"], o)
    rows = "".join(
        f'<tr class="{"tas-picked" if o is best else ""}"><td>{MODE_LABELS[m][1]} {L(MODE_LABELS[m][0])}'
        f'{"<small>" + L("★ Recommended") + "</small>" if user_pick and "Recommended" in (o.get("highlights") or []) else ""}</td>'
        f'<td>{_duration(o["duration_min"])}</td><td>{_duration(o["door_to_door_min"])}</td>'
        f'<td><b>{_inr(o["price_inr"])}</b></td>'
        f'<td>{L("✓ Picked") if o is best else _pick_button(o) if pickable else ""}</td></tr>'
        for m, o in picks.items() if m in MODE_LABELS
    )
    compare = ""
    if len(picks) > 1:
        compare = (f'<table class="tas-compare"><thead><tr><th>{L("Best by mode")}</th><th>{L("On board")}</th>'
                   f'<th>{L("Door to door")}</th><th>{L("Fare pp")}</th><th></th></tr></thead><tbody>{rows}</tbody></table>')
    alts = "".join(
        f'<li><span>{MODE_LABELS.get(o["mode"], ("", "•"))[1]} {_option_title(o)}</span>'
        f'<span>{_e(_short_date(o["depart"]))} {_e(o["depart"][11:])} · {_duration(o["duration_min"])}</span>'
        f'<b>{_inr(o["price_inr"])}</b>{_pick_button(o) if pickable else ""}</li>'
        for o in options[1:7]
    )
    return f"""
<div class="tas-card">
  <div class="tas-card-head"><span>{icon} {label}</span><span class="tas-pill">{L("Your pick") if user_pick else L("Best pick")}</span></div>
  <div class="tas-big">{_option_title(best)}</div>
  <div class="tas-muted">{_option_detail(best)}{chip}</div>
  <div class="tas-times">
    <div><b>{_e(best["depart"][11:])}</b><span class="tas-sub">{_e(_short_date(best["depart"]))}</span></div>
    <div class="tas-line"><span>{_duration(best["duration_min"])}</span></div>
    <div><b>{_e(best["arrive"][11:])}</b><span class="tas-sub">{_e(_short_date(best["arrive"]))}</span></div>
  </div>
  <div class="tas-price">{_inr(best["price_inr"])} <span class="tas-sub">{L("per person, one way · {n} traveler(s)", n=travelers)}</span></div>
  {f'<ul class="tas-why">{"".join(f"<li>{_e(T(n))}</li>" for n in notes)}</ul>' if notes else ""}
  {compare}
  {f'<details><summary>{L("Other ways to travel")}</summary><ul class="tas-list">{alts}</ul></details>' if alts else ""}
</div>"""


def _hotels(hotels: list[dict] | None, nights: int, pickable: bool = False) -> str:
    if not hotels:
        return render_message(L("Hotel"), L("No hotels matched your preferences."), "bad")
    best, rest = hotels[0], hotels[1:4]
    stars = "★" * round(best["rating"]) + "☆" * (5 - round(best["rating"]))
    alts = "".join(
        f'<li><span>{_e(h["name"])}</span><span>{_e(h["area"])} · {h["rating"]}★</span>'
        f'<b>{_inr(h["price_per_night_inr"])}</b>{_hotel_pick_button(h) if pickable else ""}</li>'
        for h in rest
    )
    return f"""
<div class="tas-card">
  <div class="tas-card-head"><span>🏨 {L("Hotel")}</span><span class="tas-pill">{L("Best match")}</span></div>
  <div class="tas-big">{_e(best["name"])}</div>
  <div class="tas-muted">📍 {_e(best["area"])} · <span class="tas-stars">{stars}</span> {best["rating"]}</div>
  <div class="tas-price">{_inr(best["price_per_night_inr"])} <span class="tas-sub">{L("per night · {n} night(s)", n=nights)}</span></div>
  {f'<details><summary>{L("Other options")}</summary><ul class="tas-list">{alts}</ul></details>' if alts else ""}
</div>"""


def _alerts(alerts: list[dict] | None) -> str:
    if not alerts:
        return ""
    items = "".join(
        f'<div class="tas-alert tas-{"warn" if a.get("severity") == "warning" else "info"}">'
        f'<span class="tas-alert-icon">{ALERT_ICONS.get(a.get("kind"), "ℹ️")}</span>'
        f'<div><b>{_e(L(str(a.get("kind", "info")).title()))}'
        f'{" · " + _e(a["day"]) if a.get("day") else ""}</b><p>{_e(T(a["message"]))}</p></div></div>'
        for a in alerts
    )
    return f'<div class="tas-section"><h4>{_e(L("Weather & local info"))}</h4><div class="tas-alerts">{items}</div></div>'


def _itinerary(days: list[dict] | None) -> str:
    if not days:
        return ""
    cards = []
    for d in days:
        when = date.fromisoformat(str(d["date"]))
        acts = "".join(f"<li>{_e(T(a))}</li>" for a in d.get("activities", [])) or f"<li>{L('Free time to explore')}</li>"
        cost = f'<span class="tas-pill">{L("{x} pp", x=_inr(d.get("est_cost_inr", 0)))}</span>' if d.get("est_cost_inr") else ""
        cards.append(
            f'<li class="tas-day"><div class="tas-day-head"><div class="tas-day-num">{L("Day {n}", n=d["day"])}</div>'
            f'<div class="tas-sub">{when:%a, %d %b}</div>{cost}</div><ul>{acts}</ul></li>'
        )
    return f'<div class="tas-section"><h4>{L("Day-by-day itinerary")}</h4><ol class="tas-days">{"".join(cards)}</ol></div>'


def _budget(b: dict | None) -> str:
    if not b:
        return ""
    travel = {"train": "Train tickets", "bus": "Bus tickets"}.get(b.get("transport_mode"), "Flights")
    parts = [(L(travel), b["flight_inr"], "#1F4E8C"), (L("Hotel"), b["hotel_inr"], "#8C2F39"),
             (L("Activities"), b["activities_inr"], "#2E7D4F"),
             (L("Food & local travel"), b.get("food_transport_inr", 0), "#D9A400")]
    total = b["total_inr"] or 1
    bar = "".join(f'<span style="width:{v / total * 100:.1f}%;background:{c}" title="{_e(n)}"></span>' for n, v, c in parts if v)
    rows = "".join(
        f'<li><span><i style="background:{c}"></i>{_e(n)}</span><b>{_inr(v)}</b></li>' for n, v, c in parts
    )
    verdict = ""
    if b.get("status") == "WITHIN_BUDGET":
        verdict = f'<div class="tas-verdict tas-ok">{L("Within budget · {x} to spare", x=_inr(b["difference_inr"]))}</div>'
    elif b.get("status") == "OVER_BUDGET":
        verdict = f'<div class="tas-verdict tas-bad">{L("Over budget by {x}", x=_inr(b["difference_inr"]))}</div>'
    tips = "".join(f"<li>{_e(T(s))}</li>" for s in b.get("suggestions") or [])
    return f"""
<div class="tas-section"><h4>{L("Cost breakdown")}</h4><div class="tas-card">
  <div class="tas-total"><span>{L("Estimated total")}</span><b>{_inr(b["total_inr"])}</b></div>
  <div class="tas-bar">{bar}</div>
  <ul class="tas-legend">{rows}</ul>
  {verdict}
  {f'<div class="tas-tips"><b>💡 {L("Ways to save")}</b><ul>{tips}</ul></div>' if tips else ""}
</div></div>"""


def _agents(results: dict) -> str:
    pills = []
    for name, (label, icon) in AGENT_LABELS.items():
        r = results.get(name)
        if not r:
            continue
        status = r.get("status", "ok")
        tone = {"ok": "ok", "partial": "warn", "error": "bad"}.get(status, "neutral")
        note = " · simulated data" if r.get("is_mock") else ""
        tip = "; ".join(r.get("errors") or []) or f"{status}{note}"
        pills.append(f'<span class="tas-agent tas-{tone}" title="{_e(tip)}">{icon} {_e(L(label))}'
                     f'{"<small>" + L("sim") + "</small>" if r.get("is_mock") else ""}</span>')
    return f'<div class="tas-agents">{"".join(pills)}</div>'


def _plan_texts(out: dict) -> list[str]:
    """Agent-written text on the dashboard, to translate in one go."""
    results = out.get("results") or {}
    texts = [h for o in (_data(results, "transport") or [])[:1] for h in o.get("highlights") or []]
    texts += [a.get("message", "") for a in _data(results, "weather") or []]
    texts += [x for d in _data(results, "itinerary") or [] for x in d.get("activities", [])]
    texts += list((_data(results, "budget") or {}).get("suggestions") or [])
    return texts + ([out["answer"]] if out.get("answer") else [])


def render_plan(out: dict, request: dict | None = None, language: str | None = None, translate: bool = True) -> str:
    """The full dashboard for a planned trip (output of ``service.plan``), in ``language``.

    ``translate=False`` uses only translations already cached (no Gemini call), for an instant redraw.
    """
    with i18n.use(language or i18n.current()):
        if translate and i18n.current() != i18n.DEFAULT:
            i18n.translate(_plan_texts(out))
        return _render_plan(out, request)


def _render_plan(out: dict, request: dict | None = None) -> str:
    results = out.get("results") or {}
    flights, hotels = _data(results, "flights"), _data(results, "hotels")
    budget = _data(results, "budget")
    req = request or {}
    if not req and (days := _data(results, "itinerary")):
        req = {"start_date": days[0]["date"], "end_date": days[-1]["date"]}
    html = []
    if req.get("origin"):
        html.append(_summary(req, budget))
    html.append(_agents(results))
    nights = 1
    if req.get("start_date"):
        nights = max((date.fromisoformat(str(req["end_date"])) - date.fromisoformat(str(req["start_date"]))).days, 1)
    travelers = int(req.get("travelers") or 1)
    options = _data(results, "transport")
    pickable = out.get("status") == "AWAITING_APPROVAL"
    getting_there = _transport(options, travelers, pickable) if options or "transport" in results else _flights(flights, travelers)
    html.append(f'<div class="tas-grid">{getting_there}{_hotels(hotels, nights, pickable)}</div>')
    html.append(_itinerary(_data(results, "itinerary")))
    html.append(_alerts(_data(results, "weather")))
    html.append(_budget(budget))
    if out.get("answer"):
        html.append(f'<details class="tas-card tas-summary"><summary>📝 {L("Orchestrator summary (plain text)")}</summary>'
                    f'<pre>{_e(T(out["answer"]))}</pre></details>')
    return f'<div class="tas-plan">{"".join(html)}</div>'


def chat_reply(out: dict, request: dict | None, language: str | None = None) -> str:
    """Short chat message in the user's language; the details live in the dashboard next to the chat."""
    results = out.get("results") or {}
    b = _data(results, "budget")
    where = f"**{request['origin']} → {request['destination']}**" if request else "your trip"
    lines = [i18n.t("updated" if out.get("changed") else "ready", language, where=where)]
    if out.get("changed") and out.get("changes"):
        lines[0] += " " + i18n.t("changed", language, what=", ".join(T(c, language) for c in out["changes"]))
    if b:
        diff = _inr(b.get("difference_inr"))
        lines.append(i18n.t("total", language, total=_inr(b["total_inr"])) + (
            i18n.t("within", language, diff=diff) if b.get("status") == "WITHIN_BUDGET" else
            i18n.t("over", language, diff=diff) if b.get("status") == "OVER_BUDGET" else "."))
    if out.get("status") == "AWAITING_APPROVAL":
        lines.append(i18n.t("review", language))
    return "\n\n".join(lines)


def render_bookings(bookings: list[dict] | None, language: str | None = None) -> str:
    """The signed-in user's booking history, newest first."""
    with i18n.use(language or i18n.current()):
        if not bookings:
            return render_message(L("No bookings yet"), L("Trips you approve and book show up here, so you can find them later."),
                                  "neutral")
        items = []
        for b in bookings:
            label, icon = MODE_LABELS.get(b.get("mode"), ("Travel", "🧭"))
            try:
                dates = f'{_short_date(b["start_date"])} – {date.fromisoformat(b["end_date"]):%d %b %Y}'
            except (KeyError, TypeError, ValueError):
                dates = ""
            total = f'<b>{_inr(b["total_inr"])}</b>' if b.get("total_inr") is not None else ""
            items.append(f"""
<li class="tas-booking">
  <div class="tas-booking-head"><b>{_e(b.get("origin", ""))} → {_e(b.get("destination", ""))}</b>{total}</div>
  <div class="tas-muted">{_e(dates)} · {_e(L("{n} traveler(s)", n=b.get("travelers", 1)))} · {_e(L("Ref"))} {_e(b.get("reference") or "—")}</div>
  <div class="tas-sub">{icon} {_e(b.get("travel") or L(label))}{" · 🏨 " + _e(b["hotel"]) if b.get("hotel") else ""}</div>
</li>""")
        return (f'<div class="tas-card"><h4 class="tas-h4">🧳 {_e(L("Your bookings ({n})", n=len(bookings)))}</h4>'
                f'<ul class="tas-list tas-bookings">{"".join(items)}</ul>'
                f'<p class="tas-sub">{_e(L("Demo bookings: no payment was taken and no real tickets were issued."))}</p></div>')


def render_booking(out: dict, language: str | None = None) -> str:
    with i18n.use(language or i18n.current()):
        if out.get("status") == "REJECTED":
            return render_message(L("Booking cancelled"),
                                  L("Nothing was booked. Change the details and plan again whenever you like."), "neutral")
        b = out.get("booking") or {}
        mode = b.get("mode") or ("flight" if b.get("flight") else None)
        label, icon = MODE_LABELS.get(mode, ("Travel", "🧭"))
        travel = b.get("travel") or b.get("flight") or "—"
        return f"""
<div class="tas-card tas-confirm">
  <div class="tas-confirm-icon">🎉</div>
  <h3>{_e(L("You're all set!"))}</h3>
  <p class="tas-muted">{_e(L("Booking reference"))}</p>
  <div class="tas-ref">{_e(b.get("reference", "—"))}</div>
  <ul class="tas-list">
    <li><span>{icon} {_e(L(label))}</span><b>{_e(travel)}</b></li>
    <li><span>🏨 {_e(L("Hotel"))}</span><b>{_e(b.get("hotel") or "—")}</b></li>
    <li><span>{_e(L("Status"))}</span><b>{_e(b.get("status", ""))}</b></li>
  </ul>
  <p class="tas-sub">{_e(L("This is a demo booking: no payment was taken and no real ticket was issued."))}</p>
</div>"""


# --------------------------------------------------------------------------
# Gradio wiring
# --------------------------------------------------------------------------
def _text(message: dict) -> str:
    """Plain text of a chat message; Gradio may hand content back as a list of parts."""
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):
        content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    elif isinstance(content, dict):
        content = content.get("text", "")
    return str(content or "").strip()


def _new_thread(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _approval_visible(status: str):
    show = status == "AWAITING_APPROVAL"
    return gr.update(visible=show)


def _user(request: gr.Request | None) -> str | None:
    return getattr(request, "username", None) if request is not None else None


CHAT_PLACEHOLDER = ("**Where to next?**<br>Tell me where you're going, when, for how long, how many people and your "
                    "budget. I'll ask if anything is missing.")
HEADER_TEXT = ("Plan a trip within India. Seven agents compare flights, trains and buses, pick a hotel, check the weather "
               "and build a day-by-day plan with a budget. Nothing is booked until you approve it.")
APPROVAL_TEXT = ("All agents have finished. Booking is the only step that commits anything, so it waits for you. "
                 "Check the plan below, then approve or reject it.")


def render_header(language: str | None = None) -> str:
    return f"""
<header class="tas-header">
  <div class="tas-brand"><span>Travel Tutor</span></div>
  <p>{_e(L(HEADER_TEXT, language))}</p>
</header>"""


def render_approval_text(language: str | None = None) -> str:
    return (f'<div class="tas-approval-text"><b>{_e(L("Review before booking", language))}</b>'
            f'<p>{_e(L(APPROVAL_TEXT, language))}</p></div>')


def render_footer(language: str | None = None) -> str:
    return (f'<div class="tas-footer">{_e(L("Flights, trains, buses and hotels use simulated data · Weather from Open-Meteo · REST API at", language))} '
            '<a href="/docs" target="_blank">/docs</a></div>')


def render_hint(text: str) -> str:
    """Small status line under the chat box (voice and translation messages)."""
    return f'<div id="tas-voice-status" class="tas-voice-status" role="status" aria-live="polite">{_e(text)}</div>'


def build_demo(agent_app, user_data=None) -> gr.Blocks:
    """``user_data`` (a ``userdata.UserData``) keeps each user's booking history and language.

    ``view`` remembers what the trip panel shows, so a language change can draw it again at once.
    """
    cities = sorted(CITIES)
    default_start = date.today() + timedelta(days=30)

    def bookings_html(request: gr.Request | None, language: str | None = None) -> str:
        user = _user(request)
        if not user or user_data is None:
            return render_bookings([], language)
        try:
            return render_bookings(user_data.bookings(user), language)
        except Exception as exc:  # noqa: BLE001 - the planner still works without the history
            return render_message("Could not load your bookings", str(exc), "bad")

    def plan_view(out: dict, req: dict | None) -> dict:
        return {"kind": "plan", "out": out, "req": req, "status": out["status"]}

    def render_view(view: dict | None, language: str, translate: bool = True):
        """(dashboard, status badge) for ``view`` in ``language``; gr.update() keeps what is shown."""
        view = view or {"kind": "empty", "status": "READY"}
        status = render_status(view.get("status", "READY"), language)
        if view["kind"] == "plan":
            return render_plan(view["out"], view["req"], language, translate), status
        if view["kind"] == "booking":
            return render_booking(view["out"], language), status
        if view["kind"] == "empty":
            return render_empty(language), status
        return gr.update(), status

    def chat_originals(history: list) -> list:
        return [i18n.original(_text(m)) if isinstance(m, dict) and m.get("role") == "assistant" else None
                for m in history or []]

    def translate_chat(history: list, language: str) -> list:
        """Assistant messages in ``language``, from translations already cached (see on_language_text)."""
        if not history:
            return history
        originals = chat_originals(history)
        return [{"role": "assistant", "content": T(o, language)} if o and o != WORKING else m
                for m, o in zip(history, originals)]

    def needs_gemini(language: str) -> bool:
        return language != i18n.DEFAULT and llm.has_key()

    def language_outputs(language: str, view: dict | None, history: list, request: gr.Request | None):
        """Every label at once, with no database or Gemini call, so a language switch is instant."""
        panel, status = render_view(view, language, translate=False)
        return (
            render_header(language), render_account(request, language), gr.update(label=L("Reply language", language)),
            gr.update(label=L("💬 Chat", language)), gr.update(label=L("📝 Form", language)),
            gr.update(label=L("🧳 My bookings", language)),
            gr.update(value=translate_chat(history, language), placeholder=L(CHAT_PLACEHOLDER, language)),
            gr.update(label=L("Try an example", language)),
            gr.update(placeholder=L("Where, when, how long, who and budget…", language)),
            gr.update(value=L("Send", language)),
            gr.update(label=L("From", language)), gr.update(label=L("To", language)),
            gr.update(label=L("Start date", language)), gr.update(label=L("End date", language)),
            gr.update(label=L("Travelers", language)), gr.update(label=L("Total budget (₹)", language)),
            gr.update(label=L("Preferences", language)), gr.update(value=L("Plan my trip", language)),
            gr.update(), gr.update(value=L("Refresh", language)),
            gr.update(value=L("Start over", language)),
            f"<h3 class='tas-h'>{_e(L('Your trip', language))}</h3>", status, render_approval_text(language),
            gr.update(value=L("Approve & book", language)), gr.update(value=L("Reject", language)),
            panel, render_footer(language), render_hint(L("Translating…", language) if needs_gemini(language) else ""),
        )

    def on_language_text(language, view, history, request: gr.Request):
        """Second step: save the choice, translate the agents' text and the chat (one Gemini call), redraw."""
        language = i18n.normalize(language)
        user = _user(request)
        if user and user_data is not None:
            try:
                user_data.set_language(user, language)
            except Exception:  # noqa: BLE001 - still used for this session
                pass
        if needs_gemini(language):
            texts = [o for o in chat_originals(history) if o and o != WORKING]
            if view and view.get("kind") == "plan":
                texts += _plan_texts(view["out"])
            i18n.translate(texts, language)
        panel = render_view(view, language, translate=False)[0] if view and view.get("kind") == "plan" else gr.update()
        return panel, translate_chat(history, language), bookings_html(request, language), render_hint("")

    def on_load(view, history, request: gr.Request):
        language = i18n.DEFAULT
        user = _user(request)
        if user and user_data is not None:
            try:
                language = user_data.language(user)
            except Exception:  # noqa: BLE001
                pass
        return (gr.update(value=language), *language_outputs(language, view, history, request))

    def on_language(language, view, history, request: gr.Request):
        return language_outputs(i18n.normalize(language), view, history, request)

    def waiting(thread) -> bool:
        return bool(thread) and "book" in (agent_app.get_state({"configurable": {"thread_id": thread}}).next or ())

    def on_plan(thread, origin, destination, start, end, travelers, budget, prefs, language):
        thread = _new_thread("form")
        try:
            req = TripRequest(origin=origin, destination=destination, start_date=date.fromisoformat(str(start)[:10]),
                              end_date=date.fromisoformat(str(end)[:10]), travelers=int(travelers or 1),
                              budget_inr=float(budget) if budget else None, raw_message=prefs or "")
        except Exception as exc:  # noqa: BLE001 - show validation problems to the user
            msg = str(exc).split("\n")[-1] if "validation" in str(exc) else str(exc)
            return (thread, render_message("Please check the trip details", msg, "bad"), render_status("ERROR", language),
                    _approval_visible("ERROR"), {"kind": "html", "status": "ERROR"})
        out = plan(agent_app, thread, req, language=language)
        req_json = req.model_dump(mode="json")
        return (thread, render_plan(out, req_json, language), render_status(out["status"], language),
                _approval_visible(out["status"]), plan_view(out, req_json))

    def on_echo(message, history):
        """Show the user's message straight away, with a placeholder reply, before the agents run."""
        message = (message or "").strip()
        if not message:
            return "", history, ""
        return "", (history or []) + [{"role": "user", "content": message},
                                      {"role": "assistant", "content": WORKING}], message

    def say(history, text):
        history.append({"role": "assistant", "content": text})

    def on_chat(message, history, thread, dashboard, language, view, request: gr.Request):
        """Runs the agents in a worker thread and updates the status badge as each one finishes."""
        message = (message or "").strip()
        if not message:
            yield history, thread, dashboard, gr.update(), gr.update(), gr.update(), view
            return
        thread = thread if thread and thread.startswith("chat-") else _new_thread("chat")
        history = [m for m in (history or []) if _text(m) != WORKING]
        if not history or _text(history[-1]) != message:
            history.append({"role": "user", "content": message})

        done: queue.Queue = queue.Queue()
        result: dict = {}

        def work():
            try:
                result["out"] = chat(agent_app, thread, message, language=language, user=_user(request), store=user_data,
                                     progress=done.put)
            except Exception as exc:  # noqa: BLE001 - shown to the user below
                result["error"] = exc
            finally:
                done.put(None)

        worker = threading.Thread(target=work, daemon=True)
        worker.start()
        finished = []
        while True:
            node = done.get()
            if node is None:
                break
            label = AGENT_LABELS.get(node, (None,))[0]
            if label:
                finished.append(node)
                detail = f"{L(label, language)} ✓ ({len(finished)}/{len(AGENT_LABELS)})"
                no = gr.update()
                yield no, no, no, render_status("PLANNING", language, detail), no, no, no
        worker.join()
        if "error" in result:
            log.exception("chat failed", exc_info=result["error"])
            yield (history, thread, render_message("Something went wrong", str(result["error"]), "bad"),
                   render_status("ERROR", language), _approval_visible("ERROR"), gr.update(), {"kind": "html", "status": "ERROR"})
            return
        out = result["out"]
        status = out["status"]
        mine = gr.update()
        if status == "NEEDS_INFO":
            say(history, out["answer"])
            panel = dashboard
            if waiting(thread):  # a plan is still waiting for approval: keep its badge and buttons
                status = "AWAITING_APPROVAL"
            view = {**(view or {"kind": "empty"}), "status": status}
        elif status in ("BOOKED", "REJECTED"):
            say(history, i18n.t("booked" if status == "BOOKED" else "cancelled", language))
            panel, thread = render_booking(out, language), _new_thread("chat")
            view = {"kind": "booking", "out": out, "status": status}
            if status == "BOOKED":
                mine = bookings_html(request, language)
        else:
            req = _request_from_state(agent_app, thread)
            say(history, chat_reply(out, req, language))
            panel = render_plan(out, req, language, translate=False)  # translated right after, see on_translate
            view = plan_view(out, req)
        yield history, thread, panel, render_status(status, language), _approval_visible(status), mine, view

    def on_translate(language, view, history):
        """After a plan: translate the agents' text and the chat in one Gemini call, then redraw."""
        language = i18n.normalize(language)
        if not needs_gemini(language):
            return gr.update(), gr.update(), gr.update()
        texts = [o for o in chat_originals(history) if o and o != WORKING]
        if view and view.get("kind") == "plan":
            texts += _plan_texts(view["out"])
        i18n.translate(texts, language)
        panel = render_view(view, language, translate=False)[0] if view and view.get("kind") == "plan" else gr.update()
        return panel, translate_chat(history, language), render_hint("")

    def on_pick(thread, service_no, history, language, view):
        try:
            out = pick(agent_app, thread, (service_no or "").strip())
        except ValueError as exc:
            return render_message("Could not switch", str(exc), "bad"), gr.update(), gr.update(), history, view
        req = _request_from_state(agent_app, thread)
        b = _data(out["results"], "budget") or {}
        if (service_no or "").startswith("hotel:"):
            note = f"🏨 {(_data(out['results'], 'hotels') or [{}])[0].get('name', '')}"
        else:
            best = (_data(out["results"], "transport") or [{}])[0]
            icon = MODE_LABELS.get(best.get("mode"), ("", "🧭"))[1]
            note = f"{icon} {best.get('service_no', '')}"
        note += " · " + i18n.t("total", language, total=_inr(b.get("total_inr"))) + "."
        history = (history or []) + [{"role": "assistant", "content": note}]
        return (render_plan(out, req, language), render_status(out["status"], language), _approval_visible(out["status"]),
                history, plan_view(out, req))

    def on_decide(thread, approved, history, language, request: gr.Request | None = None):
        try:
            out = decide(agent_app, thread, approved, user=_user(request), store=user_data)
        except ValueError as exc:
            return (thread, render_message("Nothing to approve", str(exc), "bad"), render_status("ERROR", language),
                    _approval_visible("ERROR"), history, gr.update(), {"kind": "html", "status": "ERROR"})
        history = (history or []) + [{"role": "assistant", "content": i18n.t("booked" if approved else "cancelled", language)}]
        return (_new_thread("chat"), render_booking(out, language), render_status(out["status"], language),
                _approval_visible(out["status"]), history, bookings_html(request, language) if approved else gr.update(),
                {"kind": "booking", "out": out, "status": out["status"]})

    def on_approve(thread, history, language, request: gr.Request):
        return on_decide(thread, True, history, language, request)

    def on_reject(thread, history, language, request: gr.Request):
        return on_decide(thread, False, history, language, request)

    def on_reset(language):
        return (_new_thread("chat"), [], render_empty(language), render_status("READY", language), _approval_visible("READY"),
                {"kind": "empty", "status": "READY"})

    with gr.Blocks(title="Travel Tutor · AI trip planner") as demo:
        thread = gr.State("")
        pending = gr.State("")
        view = gr.State({"kind": "empty", "status": "READY"})
        account = gr.HTML("", elem_classes="tas-account")
        header = gr.HTML(render_header())
        with gr.Row(equal_height=False):
            with gr.Column(scale=4, min_width=360, elem_classes="tas-left"):
                language = gr.Dropdown([(i18n.NATIVE[n], n) for n in i18n.LANGUAGES], value=i18n.DEFAULT,
                                       label="Reply language", elem_classes="tas-language")
                with gr.Tabs():
                    with gr.Tab("💬 Chat") as chat_tab:
                        chatbot = gr.Chatbot(
                            height=420, show_label=False, layout="bubble", feedback_options=None, group_consecutive_messages=False,
                            buttons=[], elem_classes="tas-chat",
                            placeholder=CHAT_PLACEHOLDER,
                        )
                        with gr.Row():
                            box = gr.Textbox(placeholder="Where, when, how long, who and budget…", elem_id="tas-box",
                                             show_label=False, scale=5, autofocus=True, container=False)
                            mic = gr.Button("🎤", scale=0, min_width=46, elem_id="tas-mic", elem_classes="tas-mic",
                                            variant="secondary")
                            speak = gr.Button("🔊", scale=0, min_width=46, elem_id="tas-speak", elem_classes="tas-mic",
                                              variant="secondary")
                            send = gr.Button("Send", variant="primary", scale=1, min_width=80, elem_id="tas-send")
                        hint = gr.HTML(render_hint(""), min_height=0)
                        examples = gr.Examples(EXAMPLES, inputs=box, label="Try an example")
                    with gr.Tab("📝 Form") as form_tab:
                        with gr.Row():
                            origin = gr.Dropdown(cities, value="Hyderabad", label="From")
                            dest = gr.Dropdown(cities, value="Goa", label="To")
                        with gr.Row():
                            start = gr.Textbox(label="Start date", value=default_start.isoformat(), placeholder="YYYY-MM-DD")
                            end = gr.Textbox(label="End date", value=(default_start + timedelta(days=2)).isoformat(),
                                             placeholder="YYYY-MM-DD")
                        with gr.Row():
                            travelers = gr.Slider(1, 10, value=2, step=1, label="Travelers")
                            budget = gr.Number(label="Total budget (₹)", value=40000, minimum=0, step=1000)
                        prefs = gr.Textbox(label="Preferences", lines=2,
                                           value="Relaxed veg trip, love beaches and food",
                                           placeholder="Food, pace, interests, hotel class, by train / bus / flight...")
                        plan_btn = gr.Button("Plan my trip", variant="primary", size="lg")
                    with gr.Tab("🧳 My bookings") as book_tab:
                        bookings = gr.HTML(render_bookings([]))
                        refresh = gr.Button("Refresh", variant="secondary", size="sm")
                reset = gr.Button("Start over", variant="secondary", size="sm")
            with gr.Column(scale=6, min_width=420, elem_classes="tas-right"):
                with gr.Row(elem_classes="tas-right-head"):
                    your_trip = gr.HTML("<h3 class='tas-h'>Your trip</h3>")
                    status = gr.HTML(render_status("READY"))
                with gr.Column(visible=False, elem_classes="tas-approval") as approval:
                    approval_text = gr.HTML(render_approval_text())
                    with gr.Row():
                        approve_btn = gr.Button("Approve & book", variant="primary")
                        reject_btn = gr.Button("Reject", variant="stop")

                dashboard = gr.HTML(render_empty(), elem_classes="tas-dashboard")
                # Hidden bridge for the Pick buttons inside the dashboard HTML.
                pick_input = gr.Textbox(elem_id="tas-pick-input", elem_classes="tas-hidden", show_label=False,
                                        container=False)
                pick_btn = gr.Button("pick", elem_id="tas-pick-btn", elem_classes="tas-hidden")

        footer = gr.HTML(render_footer())

        # Every action: dim the trip panel and show "Agents working" at once (BUSY_ON), run the agents
        # without Gradio's grey "processing" overlay, then undim (BUSY_OFF). `.then` runs even after an error.
        quiet = dict(show_progress="hidden")
        loading = dict(fn=lambda lang: render_status("PLANNING", lang), inputs=language, outputs=status, js=BUSY_ON, **quiet)
        plan_btn.click(**loading).then(
            on_plan, [thread, origin, dest, start, end, travelers, budget, prefs, language],
            [thread, dashboard, status, approval, view], **quiet).then(None, js=BUSY_OFF_SCROLL)
        for trigger in (box.submit, send.click):
            trigger(on_echo, [box, chatbot], [box, chatbot, pending], queue=False, **quiet).then(**loading).then(
                on_chat, [pending, chatbot, thread, dashboard, language, view],
                [chatbot, thread, dashboard, status, approval, bookings, view], **quiet).then(None, js=BUSY_OFF).then(
                on_translate, [language, view, chatbot], [dashboard, chatbot, hint], **quiet)
        pick_btn.click(**loading).then(on_pick, [thread, pick_input, chatbot, language, view],
                                       [dashboard, status, approval, chatbot, view], **quiet).then(None, js=BUSY_OFF)
        for btn, fn in ((approve_btn, on_approve), (reject_btn, on_reject)):
            btn.click(**loading).then(fn, [thread, chatbot, language],
                                      [thread, dashboard, status, approval, chatbot, bookings, view],
                                      **quiet).then(None, js=BUSY_OFF)
        reset.click(on_reset, language, [thread, chatbot, dashboard, status, approval, view])
        translated = [header, account, language, chat_tab, form_tab, book_tab, chatbot, examples.dataset, box, send, origin, dest, start, end,
                      travelers, budget, prefs, plan_btn, bookings, refresh, reset, your_trip, status, approval_text,
                      approve_btn, reject_btn, dashboard, footer]
        mic.click(None, js="() => ttVoice(document.querySelector('#tas-mic'))")
        speak.click(None, js="() => ttSpeak()")
        translated.append(hint)
        slow = dict(fn=on_language_text, inputs=[language, view, chatbot], outputs=[dashboard, chatbot, bookings, hint], **quiet)
        language.input(on_language, [language, view, chatbot], translated, **quiet).then(**slow)
        def on_refresh(lang, request: gr.Request):
            return bookings_html(request, lang)

        refresh.click(on_refresh, language, bookings)
        demo.load(on_load, [view, chatbot], [language] + translated).then(**slow)
    return demo


def render_account(request: gr.Request, language: str | None = None) -> str:
    """'Signed in as …' with a sign-out link (the user comes from the login cookie, see auth.py)."""
    user = getattr(request, "username", None)
    if not user:
        return ""
    return (f'<div class="tas-account-bar">{_e(L("Signed in as", language))} <b>{_e(user)}</b> · '
            f'<a href="/logout">{_e(L("Sign out", language))}</a></div>')


def _request_from_state(agent_app, thread: str) -> dict | None:
    values = agent_app.get_state({"configurable": {"thread_id": thread}}).values
    req = values.get("request")
    if req is None:
        return None
    return TripRequest.model_validate(req).model_dump(mode="json") if not isinstance(req, TripRequest) else req.model_dump(mode="json")


# Look: an Indian railway platform. The yellow station nameboard (black letters on
# signal yellow) is the one loud element, used for the route and the brand; the rest
# is quiet: concrete-grey page, white panels, coach blue for actions.
#   page #ECEEEA   panel #FFFFFF   line #D3D7D0   ink #22262A
#   board yellow #F6C700   coach blue #1F4E8C   maroon #8C2F39   signal green #2E7D4F
COACH_BLUE = gr.themes.Color(
    name="coach_blue", c50="#EEF3FA", c100="#D9E4F2", c200="#B3C8E4", c300="#82A3CF", c400="#4F79B3",
    c500="#1F4E8C", c600="#1A447C", c700="#15386A", c800="#112D56", c900="#0C2140", c950="#08162B",
)
MAROON = gr.themes.Color(
    name="maroon", c50="#FAEFF0", c100="#F2D9DC", c200="#E3B1B7", c300="#CE8089", c400="#B0505C",
    c500="#8C2F39", c600="#7A2832", c700="#66212A", c800="#511A21", c900="#3C1318", c950="#280D10",
)

THEME = gr.themes.Base(
    primary_hue=COACH_BLUE, secondary_hue=COACH_BLUE, neutral_hue="stone",
    # Hind covers Latin and Devanagari (Hindi); Noto Sans Telugu covers Telugu.
    font=[gr.themes.GoogleFont("Hind", weights=(400, 500, 600, 700)),
          gr.themes.GoogleFont("Noto Sans Telugu", weights=(400, 500, 600, 700)), "ui-sans-serif", "system-ui", "sans-serif"],
    radius_size="sm",
).set(
    body_background_fill="#ECEEEA", body_text_color="#22262A", body_text_color_subdued="#5B625C",
    background_fill_primary="#FFFFFF", background_fill_secondary="#F5F6F3",
    block_background_fill="#FFFFFF", block_border_color="#D3D7D0", block_border_width="1px", block_shadow="none",
    block_label_text_color="#5B625C", block_title_text_color="#22262A",
    border_color_primary="#D3D7D0", border_color_accent="#1F4E8C",
    input_background_fill="#FFFFFF", input_border_color="#C4C9C1", input_border_color_focus="#1F4E8C", input_shadow="none",
    button_primary_background_fill="#1F4E8C", button_primary_background_fill_hover="#15386A",
    button_primary_text_color="#FFFFFF", button_primary_border_color="#1F4E8C",
    button_secondary_background_fill="#FFFFFF", button_secondary_background_fill_hover="#F5F6F3",
    button_secondary_border_color="#C4C9C1", button_secondary_text_color="#22262A",
    button_cancel_background_fill="#FFFFFF", button_cancel_background_fill_hover="#FAEFF0",
    button_cancel_border_color="#8C2F39", button_cancel_text_color="#8C2F39",
    button_large_text_weight="600", button_small_text_weight="500", button_large_radius="6px", button_small_radius="6px",
    color_accent_soft="#EEF3FA", shadow_drop="none", shadow_drop_lg="none",
)

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,500..900&display=swap');
.gradio-container { max-width: 1240px !important; margin: 0 auto; --tt-yellow:#F6C700; --tt-blue:#1F4E8C;
  --tt-maroon:#8C2F39; --tt-green:#2E7D4F; --tt-line:#D3D7D0; --tt-ink:#22262A; --tt-sub:#5B625C;
  --tt-display:'Archivo', 'Arial Narrow', sans-serif; }
.gradio-container :focus-visible { outline: 3px solid var(--tt-yellow) !important; outline-offset: 2px; }
footer { opacity:.7; }

/* Header: the brand is a small station nameboard */
.tas-account-bar { text-align:right; font-size:14px; color:var(--tt-sub); margin-bottom:-8px; }
.tas-account-bar a { color:var(--tt-blue); font-weight:600; }
.tas-header { display:flex; flex-wrap:wrap; align-items:center; gap:14px 28px; padding:6px 0 14px;
  border-bottom:1px solid var(--tt-line); }
.tas-brand span { display:inline-block; font-family:var(--tt-display); font-stretch:75%; font-weight:850;
  font-size:30px; line-height:1; letter-spacing:.01em; color:#000; background:var(--tt-yellow);
  padding:10px 18px 8px; border:3px solid #000; box-shadow:inset 0 0 0 3px var(--tt-yellow), inset 0 0 0 5px #000; }
.tas-header p { margin:0; max-width:62ch; font-size:15.5px; line-height:1.5; color:var(--tt-sub); }

/* Right column head and status */
.tas-h { margin:0; font-family:var(--tt-display); font-stretch:87.5%; font-size:24px; font-weight:800; }
.tas-right-head { align-items:center; justify-content:space-between; }
.tas-status { display:inline-flex; align-items:center; gap:8px; padding:5px 12px; border-radius:4px;
  font-size:14px; font-weight:600; float:right; }
.tas-dot { width:8px; height:8px; border-radius:50%; background:currentColor; }
.tas-neutral { background:#E3E6E0; color:#3E443F; } .tas-info { background:#EEF3FA; color:#1F4E8C; }
.tas-warn { background:#FFF4C2; color:#6B5300; } .tas-ok { background:#E3F1E8; color:#215C39; }
.tas-bad { background:#FAEFF0; color:#7A2832; }

/* Empty state: the agent pipeline drawn as a stopping pattern */
.tas-empty { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:28px; align-items:start;
  padding:28px; background:#fff; border:1px solid var(--tt-line); border-radius:8px; color:var(--tt-ink); }
.tas-empty h3 { margin:0 0 8px; font-family:var(--tt-display); font-stretch:87.5%; font-size:22px; font-weight:800; }
.tas-empty p { margin:0; color:var(--tt-sub); max-width:40ch; line-height:1.55; }
.tas-steps { list-style:none; margin:0; padding:0; position:relative; }
.tas-steps::before { content:""; position:absolute; left:7px; top:10px; bottom:10px; width:3px; background:var(--tt-ink); }
.tas-step { position:relative; display:flex; gap:8px; align-items:center; padding:5px 0 5px 28px; font-size:14.5px; }
.tas-step::before { content:""; position:absolute; left:2px; width:13px; height:13px; border-radius:50%;
  background:#fff; border:3px solid var(--tt-ink); box-sizing:border-box; }
.tas-step-hitl { font-weight:700; }
.tas-step-hitl::before { background:var(--tt-yellow); }

/* Plan */
.tas-plan { display:flex; flex-direction:column; gap:18px; color:var(--tt-ink); }
.tas-card { background:#fff; border:1px solid var(--tt-line); border-radius:8px; padding:18px; }
.tas-hero-card { padding:22px; background:#fff; border:1px solid var(--tt-line); border-radius:8px; }
.tas-route { display:flex; align-items:center; gap:0; }
.tas-board { flex:0 1 auto; min-width:0; background:var(--tt-yellow); border:3px solid #000;
  box-shadow:inset 0 0 0 3px var(--tt-yellow), inset 0 0 0 5px #000; padding:14px 20px 11px; }
.tas-city { display:block; font-family:var(--tt-display); font-stretch:70%; font-weight:900; font-size:clamp(26px,4vw,42px);
  line-height:1; text-transform:uppercase; letter-spacing:.02em; color:#000; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.tas-track { flex:1 1 60px; position:relative; height:22px; margin:0 -1px; min-width:48px;
  background:
    linear-gradient(#5B625C,#5B625C) 0 6px/100% 2px no-repeat,
    linear-gradient(#5B625C,#5B625C) 0 14px/100% 2px no-repeat,
    repeating-linear-gradient(90deg,#A9AEA6 0 4px,transparent 4px 12px) 0 3px/100% 16px no-repeat; }
.tas-track span { position:absolute; left:50%; top:50%; transform:translate(-50%,-50%); background:#fff;
  padding:0 6px; font-size:20px; line-height:1; }
.tas-facts { display:grid; grid-template-columns:1.6fr 1fr 1fr 1.3fr; margin-top:20px; }
.tas-facts > div { display:flex; flex-direction:column; gap:2px; padding:0 14px; border-left:1px solid var(--tt-line); }
.tas-facts > div:first-child { padding-left:0; border-left:0; }
.tas-facts b { font-family:var(--tt-display); font-stretch:87.5%; font-size:19px; font-weight:750; font-variant-numeric:tabular-nums; }
.tas-sub { font-size:13px; color:var(--tt-sub); font-weight:500; }
.tas-muted { color:var(--tt-sub); font-weight:500; }
.tas-agents { display:flex; flex-wrap:wrap; gap:6px 14px; font-size:13.5px; }
.tas-agent { display:inline-flex; align-items:center; gap:4px; padding:0; background:none !important; font-weight:600; }
.tas-agent::before { content:""; order:-1; width:7px; height:7px; border-radius:50%; background:currentColor; margin-right:3px; }
.tas-agent small { margin-left:4px; font-size:11.5px; font-weight:500; color:var(--tt-sub); }
.tas-agent small::before { content:"("; } .tas-agent small::after { content:")"; }
.tas-grid { display:grid; grid-template-columns:1fr 1fr; gap:18px; align-items:start; }
.tas-left .placeholder { padding:0 18px; }
.tas-card-head { display:flex; justify-content:space-between; align-items:center; font-weight:600; color:var(--tt-sub);
  font-size:14px; margin-bottom:6px; }
.tas-pill { background:#EEF3FA; color:var(--tt-blue); padding:2px 8px; border-radius:4px; font-size:12.5px; font-weight:600; }
.tas-big { font-family:var(--tt-display); font-stretch:87.5%; font-size:21px; font-weight:800; line-height:1.2; margin-bottom:2px; }
.tas-big .tas-muted { font-family:inherit; font-weight:600; }
.tas-times { display:flex; align-items:center; gap:12px; margin:14px 0 10px; }
.tas-times > div:not(.tas-line) { display:flex; flex-direction:column; }
.tas-times b { font-family:var(--tt-display); font-stretch:87.5%; font-size:24px; font-weight:800; font-variant-numeric:tabular-nums; }
.tas-line { flex:1; text-align:center; font-size:13px; color:var(--tt-sub); border-bottom:2px solid var(--tt-ink); padding-bottom:4px; position:relative; }
.tas-line::before, .tas-line::after { content:""; position:absolute; bottom:-6px; width:10px; height:10px; border-radius:50%;
  background:#fff; border:2px solid var(--tt-ink); box-sizing:border-box; }
.tas-line::before { left:0; } .tas-line::after { right:0; }
.tas-price { font-family:var(--tt-display); font-stretch:87.5%; font-size:26px; font-weight:850; color:var(--tt-ink);
  margin-top:12px; font-variant-numeric:tabular-nums; }
.tas-price .tas-sub { font-family:'Hind', sans-serif; font-weight:500; font-stretch:100%; }
.tas-hidden { display:none !important; }
.tas-mic { font-size:18px !important; padding:0 !important; }
.tas-mic.tas-listening { background:#FAEFF0; border-color:var(--tt-maroon); animation:tas-pulse 1s ease-in-out infinite; }
@keyframes tas-pulse { 50% { box-shadow:0 0 0 4px rgba(140,47,57,.25); } }
@media (prefers-reduced-motion: reduce) { .tas-mic.tas-listening { animation:none; } }
.tas-voice-status { min-height:0; font-size:13px; color:var(--tt-sub); }
.tas-voice-status:empty { display:none; }
.tas-pick { border:1px solid var(--tt-blue); background:#fff; color:var(--tt-blue); font-weight:600; font-size:13px;
  padding:2px 12px; border-radius:4px; cursor:pointer; margin-left:8px; font-family:inherit; }
.tas-pick:hover { background:var(--tt-blue); color:#fff; }
.tas-chip { display:inline-block; margin-left:8px; padding:1px 7px; border-radius:4px; font-size:12px; font-weight:600; }
.tas-why { margin:10px 0 0; padding-left:18px; font-size:14px; color:#3E443F; } .tas-why li { margin:2px 0; }
.tas-compare { width:100%; border-collapse:collapse !important; border:none !important; margin-top:14px; font-size:14px; }
.tas-compare th, .tas-compare td { border:none !important; white-space:nowrap; background:transparent; }
.tas-compare th { text-align:left; font-weight:500; color:var(--tt-sub); font-size:12.5px; padding:4px 6px; border-bottom:2px solid var(--tt-ink) !important; }
.tas-compare td { padding:7px 6px; border-bottom:1px solid #E6E8E3 !important; font-variant-numeric:tabular-nums; }
.tas-compare td small { display:block; font-size:11.5px; color:var(--tt-green); font-weight:600; }
.tas-compare tr.tas-picked td { background:#FFF8D6; }
.tas-compare td:last-child { color:var(--tt-blue); font-weight:600; font-size:13px; }
.tas-stars { color:#B88A00; letter-spacing:1px; }
.tas-card details { margin-top:12px; font-size:14px; }
.tas-card summary { cursor:pointer; color:var(--tt-blue); font-weight:600; }
.tas-list { list-style:none; padding:0; margin:8px 0 0; }
.tas-list li { display:flex; justify-content:space-between; align-items:center; gap:10px; padding:7px 0;
  border-top:1px solid #E6E8E3; font-size:14px; font-variant-numeric:tabular-nums; }
.tas-h4 { margin:0 0 8px; font-family:var(--tt-display); font-stretch:87.5%; font-size:20px; font-weight:800; }
.tas-bookings li.tas-booking { display:block; padding:10px 0; }
.tas-booking-head { display:flex; justify-content:space-between; gap:10px; font-size:15px; }
.tas-section h4 { margin:4px 0 12px; font-family:var(--tt-display); font-stretch:87.5%; font-size:20px; font-weight:800; }

/* Itinerary: each day is a stop on the line */
.tas-days { list-style:none; margin:0; padding:0 0 0 6px; background:#fff; border:1px solid var(--tt-line); border-radius:8px;
  padding:18px 18px 4px 18px; }
.tas-day { position:relative; padding:0 0 16px 28px; border-left:3px solid var(--tt-ink); margin-left:6px; }
.tas-day:last-child { border-left-color:transparent; }
.tas-day::before { content:""; position:absolute; left:-9px; top:2px; width:15px; height:15px; border-radius:50%;
  background:#fff; border:3px solid var(--tt-ink); box-sizing:border-box; }
.tas-day-head { display:flex; align-items:baseline; gap:10px; flex-wrap:wrap; margin-bottom:4px; }
.tas-day-num { font-family:var(--tt-display); font-stretch:87.5%; font-size:18px; font-weight:800; }
.tas-day-head .tas-pill { margin-left:auto; }
.tas-day ul { margin:0; padding-left:18px; font-size:14.5px; line-height:1.5; max-width:70ch; } .tas-day li { margin:3px 0; }

.tas-alerts { display:grid; grid-template-columns:repeat(auto-fill,minmax(240px,1fr)); gap:10px; }
.tas-alert { display:flex; gap:10px; padding:12px 14px; border-radius:6px; color:var(--tt-ink); background:#fff;
  border:1px solid var(--tt-line); }
.tas-alert.tas-warn { border-left:5px solid var(--tt-yellow); }
.tas-alert-icon { font-size:20px; } .tas-alert p { margin:2px 0 0; font-size:14px; color:#3E443F; line-height:1.45; }

.tas-total { display:flex; justify-content:space-between; align-items:baseline; }
.tas-total b { font-family:var(--tt-display); font-stretch:87.5%; font-size:32px; font-weight:850; font-variant-numeric:tabular-nums; }
.tas-bar { display:flex; height:14px; overflow:hidden; margin:12px 0 14px; background:#E6E8E3; gap:2px; }
.tas-legend { list-style:none; padding:0; margin:0; display:grid; grid-template-columns:1fr 1fr; gap:6px 24px; font-size:14px; }
.tas-legend li { display:flex; justify-content:space-between; font-variant-numeric:tabular-nums; }
.tas-legend i { display:inline-block; width:10px; height:10px; margin-right:8px; }
.tas-verdict { margin-top:14px; padding:10px 14px; border-radius:4px; font-weight:600; }
.tas-tips { margin-top:12px; font-size:14px; } .tas-tips ul { margin:6px 0 0; padding-left:18px; }
.tas-note p { margin:4px 0 0; }
.tas-summary summary { cursor:pointer; font-weight:600; color:var(--tt-blue); }
.tas-summary pre { white-space:pre-wrap; font-size:13px; margin:10px 0 0; background:#F5F6F3; padding:12px; border-radius:4px; }

/* Booking confirmation: the reference is shown on a nameboard */
.tas-confirm { text-align:center; padding:30px; } .tas-confirm h3 { margin:4px 0 14px; font-family:var(--tt-display);
  font-stretch:87.5%; font-size:28px; font-weight:850; }
.tas-confirm-icon { font-size:40px; } .tas-confirm .tas-list { max-width:380px; margin:16px auto; text-align:left; }
.tas-ref { display:inline-block; font-family:var(--tt-display); font-stretch:75%; font-size:30px; font-weight:900;
  letter-spacing:.08em; color:#000; background:var(--tt-yellow); border:3px solid #000; padding:8px 18px 6px;
  box-shadow:inset 0 0 0 3px var(--tt-yellow), inset 0 0 0 5px #000; margin-top:4px; }

/* Approval: white panel with the platform-edge yellow line */
.tas-approval { border:1px solid var(--tt-line); border-left:8px solid var(--tt-yellow); border-radius:6px;
  padding:14px 16px; background:#fff; gap:12px; }
.tas-approval .html-container { padding:0 !important; } .tas-approval-text { background:transparent; }
.tas-approval-text b { font-family:var(--tt-display); font-stretch:87.5%; font-size:19px; font-weight:800; }
.tas-approval-text p { margin:4px 0 0; color:var(--tt-sub); font-size:14.5px; max-width:65ch; }
.tas-footer { text-align:center; color:var(--tt-sub); font-size:13px; margin-top:10px; }
.tas-footer a { color:var(--tt-blue); }

@media (max-width: 760px) {
  .tas-grid, .tas-legend { grid-template-columns:1fr; }
  .tas-facts { grid-template-columns:1fr 1fr; row-gap:14px; }
  .tas-facts > div:nth-child(3) { padding-left:0; border-left:0; }
  .tas-empty { grid-template-columns:1fr; }
  .tas-brand span { font-size:24px; }
  .tas-board { padding:10px 12px 8px; }
  .tas-compare { display:block; overflow-x:auto; }
}

/* ---- Smoothness ---- */
.tas-right .html-container, .tas-left .html-container, .html-container:has(.tas-header), .html-container:has(.tas-account-bar) { padding:0 !important; }
.tas-dashboard { transition:opacity .25s ease, filter .25s ease; }
body.tas-busy .tas-dashboard { opacity:.45; filter:saturate(.4); pointer-events:none; }
body.tas-busy .tas-approval { opacity:.6; pointer-events:none; }
.tas-status { transition:background-color .2s ease, color .2s ease; }
/* "Agents working": a small train running along a track inside the status badge */
.tas-run { position:relative; width:30px; height:8px; overflow:hidden;
  background:linear-gradient(currentColor,currentColor) 0 50%/100% 2px no-repeat; opacity:.9; }
.tas-run i { position:absolute; top:0; left:-12px; width:12px; height:8px; border-radius:2px; background:currentColor;
  animation:tas-run 1.1s cubic-bezier(.45,0,.55,1) infinite; }
@keyframes tas-run { from { left:-12px; } to { left:30px; } }

/* One moment when a plan arrives: the boards settle in, the track is laid, the train crosses it */
.tas-board { animation:tas-board .45s cubic-bezier(.2,.7,.2,1) both; }
.tas-board:last-child { animation-delay:.5s; }
.tas-track { transform-origin:left center; animation:tas-lay .5s .12s cubic-bezier(.4,0,.2,1) both; }
.tas-track span { animation:tas-cross .65s .2s cubic-bezier(.3,0,.2,1) both; }
@keyframes tas-board { from { opacity:0; transform:translateY(6px); } to { opacity:1; transform:none; } }
@keyframes tas-lay { from { transform:scaleX(0); } to { transform:scaleX(1); } }
@keyframes tas-cross { from { left:0; opacity:0; } 20% { opacity:1; } to { left:50%; } }

/* Chat */
.tas-chat .placeholder { padding:0 20px; color:var(--tt-sub); }
.tas-chat .message-row .message, .tas-chat .bubble { border-radius:10px !important; }
.tas-chat .user-row .message, .tas-chat .message.user { background:var(--tt-blue) !important; color:#fff !important;
  border-color:var(--tt-blue) !important; }
.tas-chat .user-row .message *, .tas-chat .message.user * { color:#fff !important; }
.tas-chat .bot-row .message, .tas-chat .message.bot { background:#F5F6F3 !important; border-color:#E6E8E3 !important; }
.tas-chat .message-row { animation:tas-msg .2s ease-out both; }
@keyframes tas-msg { from { opacity:0; transform:translateY(4px); } to { opacity:1; transform:none; } }
.tas-left button.secondary.sm { border:none !important; background:transparent !important; color:var(--tt-sub) !important;
  text-decoration:underline; text-underline-offset:3px; box-shadow:none !important; }
.tas-left button.secondary.sm:hover { color:var(--tt-ink) !important; }
button { transition:background-color .15s ease, border-color .15s ease, color .15s ease; }
.tas-card details[open] > :not(summary) { animation:tas-msg .2s ease-out both; }
@media (prefers-reduced-motion: reduce) { .gradio-container *, .gradio-container *::before { transition:none !important; animation:none !important; } }
"""

# The dashboard is designed for a light background; keep it readable when the
# browser prefers dark mode.
WORKING = "Working on your trip…"

BUSY_ON = "(...a) => { document.body.classList.add('tas-busy'); return a; }"
BUSY_OFF = "(...a) => { document.body.classList.remove('tas-busy'); return a; }"
# After planning from the form on a phone, the trip sits below the form: bring it into view.
BUSY_OFF_SCROLL = ("(...a) => { document.body.classList.remove('tas-busy'); if (window.innerWidth < 900) {"
                   " const r = document.querySelector('.tas-right'); if (r) r.scrollIntoView({behavior: "
                   "matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start'}); }"
                   " return a; }")

# Voice: the browser's own speech recognition and speech synthesis (Chrome, Edge, Safari),
# in the reply language. Speech becomes a normal chat message, so it can plan a trip
# or change one ("make it 3 days"). Nothing is recorded or sent anywhere else by the app.
VOICE_JS = r"""
const ttLang = () => {
  const v = (document.querySelector('.tas-language input') || {}).value || '';
  return /Telugu|తెలుగు/.test(v) ? 'te-IN' : /Hindi|हिन्दी/.test(v) ? 'hi-IN' : 'en-IN';
};
const ttSay = (key) => {
  const l = ttLang().slice(0, 2);
  const t = {
    listen: {en: 'Listening… speak now', hi: 'सुन रहा हूँ… अब बोलिए', te: 'వింటున్నాను… ఇప్పుడు మాట్లాడండి'},
    none: {en: 'Voice input needs Chrome or Edge.', hi: 'आवाज़ के लिए Chrome या Edge चाहिए।', te: 'వాయిస్ కోసం Chrome లేదా Edge కావాలి.'},
    blocked: {en: 'Microphone is blocked: allow it from the address bar.', hi: 'माइक्रोफ़ोन बंद है: एड्रेस बार से अनुमति दें।', te: 'మైక్రోఫోన్ బ్లాక్ అయింది: అడ్రస్ బార్ నుండి అనుమతించండి.'},
    missed: {en: "I didn't catch that. Try again.", hi: 'सुनाई नहीं दिया, फिर से बोलिए।', te: 'వినిపించలేదు, మళ్ళీ చెప్పండి.'},
    quiet: {en: 'Nothing to read yet.', hi: 'अभी पढ़ने को कुछ नहीं है।', te: 'చదవడానికి ఇంకా ఏమీ లేదు.'},
  }[key];
  return t[l] || t.en;
};
const ttStatus = (text) => { const s = document.querySelector('#tas-voice-status'); if (s) s.textContent = text || ''; };
window.ttVoice = (btn) => {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { ttStatus(ttSay('none')); return; }
  if (window.ttRec) { window.ttRec.stop(); return; }
  const box = document.querySelector('#tas-box textarea, #tas-box input');
  const rec = new SR();
  rec.lang = ttLang(); rec.interimResults = true; rec.maxAlternatives = 1; rec.continuous = false;
  let heard = '', failed = false;
  rec.onresult = (e) => {
    heard = Array.from(e.results).map(r => r[0].transcript).join(' ').trim();
    box.value = heard; box.dispatchEvent(new Event('input', {bubbles: true}));
  };
  rec.onerror = (e) => { failed = true; ttStatus(ttSay(e.error === 'not-allowed' || e.error === 'service-not-allowed' ? 'blocked' : 'missed')); };
  rec.onend = () => {
    window.ttRec = null; btn.classList.remove('tas-listening'); btn.setAttribute('aria-pressed', 'false');
    if (heard) { ttStatus(''); setTimeout(() => document.querySelector('#tas-send').click(), 200); }
    else if (!failed) ttStatus(ttSay('missed'));
  };
  window.ttRec = rec; btn.classList.add('tas-listening'); btn.setAttribute('aria-pressed', 'true');
  ttStatus(ttSay('listen')); rec.start();
};
window.ttSpeak = () => {
  if (!window.speechSynthesis) { ttStatus(ttSay('none')); return; }
  if (speechSynthesis.speaking) { speechSynthesis.cancel(); return; }
  const bots = document.querySelectorAll('.tas-chat .bot.message, .tas-chat .message.bot, .tas-chat [data-testid="bot"]');
  const text = bots.length ? bots[bots.length - 1].innerText.trim() : '';
  if (!text) { ttStatus(ttSay('quiet')); return; }
  const u = new SpeechSynthesisUtterance(text.replace(/[*_#]/g, ''));
  u.lang = ttLang();
  const voice = speechSynthesis.getVoices().find(v => v.lang && v.lang.replace('_', '-').startsWith(u.lang.slice(0, 2)));
  if (voice) u.voice = voice;
  speechSynthesis.speak(u);
};
"""
FORCE_LIGHT = "() => { document.body.classList.remove('dark');" + VOICE_JS + "}"
