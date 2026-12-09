"""Gradio front end: theme, layout and the HTML trip dashboard.

The REST API lives in app.py. This module only turns the output of
``service.plan`` / ``service.chat`` / ``service.decide`` into something
pleasant to look at, so the agents and the API stay untouched.

* ``render_*`` functions are pure (dict in, HTML string out) and unit tested.
* ``build_demo`` wires them into a Gradio Blocks app.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from html import escape
from pathlib import Path
from typing import Any

import gradio as gr

from travel_agents.contracts import TripRequest
from travel_agents.data.destinations import CITIES
from travel_agents.service import chat, decide, pick, plan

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


def render_status(status: str) -> str:
    label, tone = STATUS_BADGES.get(status, (status.replace("_", " ").title(), "neutral"))
    return f'<div class="tas-status tas-{tone}"><span class="tas-dot"></span>{_e(label)}</div>'


def render_empty() -> str:
    steps = "".join(
        f'<div class="tas-step"><span>{icon}</span><b>{_e(label)}</b></div>' for label, icon in AGENT_LABELS.values()
    )
    return f"""
<div class="tas-empty">
  <div class="tas-empty-icon">🧳</div>
  <h3>Your trip plan will appear here</h3>
  <p>Describe a trip in the chat or fill in the form. Seven agents work on it together,
     then you review the plan and approve the booking.</p>
  <div class="tas-steps">{steps}<div class="tas-step tas-step-hitl"><span>✅</span><b>You approve</b></div></div>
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
        cap = f'<span class="tas-sub">of {_inr(budget["budget_inr"])} budget</span>'
    return f"""
<div class="tas-hero-card">
  <div class="tas-route">
    <div><span class="tas-sub">From</span><div class="tas-city">{_e(req["origin"])}</div></div>
    <div class="tas-plane">{_e(MODE_LABELS.get((budget or {}).get("transport_mode"), ("", "✈"))[1])}</div>
    <div><span class="tas-sub">To</span><div class="tas-city">{_e(req["destination"])}</div></div>
  </div>
  <div class="tas-facts">
    <div><span class="tas-sub">Dates</span><b>{start:%d %b} – {end:%d %b %Y}</b></div>
    <div><span class="tas-sub">Length</span><b>{days} day{"s" if days != 1 else ""}</b></div>
    <div><span class="tas-sub">Travelers</span><b>{trav}</b></div>
    <div><span class="tas-sub">Estimated total</span><b>{total}</b>{cap}</div>
  </div>
</div>"""


def _flights(flights: list[dict] | None, travelers: int) -> str:
    if not flights:
        return render_message("Flights", "No flight options were found for this route.", "bad")
    best, rest = flights[0], flights[1:4]
    stops = "Non-stop" if best.get("stops", 0) == 0 else f'{best["stops"]} stop'
    alts = "".join(
        f'<li><span>{_e(f["airline"])} {_e(f["flight_no"])}</span><span>{_e(f["depart"][11:])} · '
        f'{_duration(f.get("duration_min", 0))}</span><b>{_inr(f["price_inr"])}</b></li>'
        for f in rest
    )
    return f"""
<div class="tas-card">
  <div class="tas-card-head"><span>✈️ Flight</span><span class="tas-pill">Best pick</span></div>
  <div class="tas-big">{_e(best["airline"])} <span class="tas-muted">{_e(best["flight_no"])}</span></div>
  <div class="tas-times">
    <div><b>{_e(best["depart"][11:])}</b><span class="tas-sub">{_e(best["depart"][:10])}</span></div>
    <div class="tas-line"><span>{_duration(best.get("duration_min", 0))} · {stops}</span></div>
    <div><b>{_e(best["arrive"][11:])}</b><span class="tas-sub">{_e(best["arrive"][:10])}</span></div>
  </div>
  <div class="tas-price">{_inr(best["price_inr"])} <span class="tas-sub">per person, one way · {travelers} traveler(s)</span></div>
  {f'<details><summary>Other options</summary><ul class="tas-list">{alts}</ul></details>' if alts else ""}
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
            f'title="Plan with this option instead">Pick</button>')


def _transport(options: list[dict] | None, travelers: int, pickable: bool = False) -> str:
    """Best way to travel (flight, train or bus) plus a side-by-side comparison of the modes."""
    if not options:
        return render_message("Getting there", "No flights, trains or buses were found for this route.", "bad")
    best = options[0]
    label, icon = MODE_LABELS.get(best["mode"], ("Travel", "🧭"))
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
        f'<tr class="{"tas-picked" if o is best else ""}"><td>{MODE_LABELS[m][1]} {MODE_LABELS[m][0]}'
        f'{"<small>★ Recommended</small>" if user_pick and "Recommended" in (o.get("highlights") or []) else ""}</td>'
        f'<td>{_duration(o["duration_min"])}</td><td>{_duration(o["door_to_door_min"])}</td>'
        f'<td><b>{_inr(o["price_inr"])}</b></td>'
        f'<td>{"✓ Picked" if o is best else _pick_button(o) if pickable else ""}</td></tr>'
        for m, o in picks.items() if m in MODE_LABELS
    )
    compare = ""
    if len(picks) > 1:
        compare = ('<table class="tas-compare"><thead><tr><th>Best by mode</th><th>On board</th><th>Door to door</th>'
                   f'<th>Fare pp</th><th></th></tr></thead><tbody>{rows}</tbody></table>')
    alts = "".join(
        f'<li><span>{MODE_LABELS.get(o["mode"], ("", "•"))[1]} {_option_title(o)}</span>'
        f'<span>{_e(_short_date(o["depart"]))} {_e(o["depart"][11:])} · {_duration(o["duration_min"])}</span>'
        f'<b>{_inr(o["price_inr"])}</b>{_pick_button(o) if pickable else ""}</li>'
        for o in options[1:7]
    )
    return f"""
<div class="tas-card">
  <div class="tas-card-head"><span>{icon} {label}</span><span class="tas-pill">{"Your pick" if user_pick else "Best pick"}</span></div>
  <div class="tas-big">{_option_title(best)}</div>
  <div class="tas-muted">{_option_detail(best)}{chip}</div>
  <div class="tas-times">
    <div><b>{_e(best["depart"][11:])}</b><span class="tas-sub">{_e(_short_date(best["depart"]))}</span></div>
    <div class="tas-line"><span>{_duration(best["duration_min"])}</span></div>
    <div><b>{_e(best["arrive"][11:])}</b><span class="tas-sub">{_e(_short_date(best["arrive"]))}</span></div>
  </div>
  <div class="tas-price">{_inr(best["price_inr"])} <span class="tas-sub">per person, one way · {travelers} traveler(s)</span></div>
  {f'<ul class="tas-why">{"".join(f"<li>{_e(n)}</li>" for n in notes)}</ul>' if notes else ""}
  {compare}
  {f'<details><summary>Other ways to travel</summary><ul class="tas-list">{alts}</ul></details>' if alts else ""}
</div>"""


def _hotels(hotels: list[dict] | None, nights: int) -> str:
    if not hotels:
        return render_message("Hotel", "No hotels matched your preferences.", "bad")
    best, rest = hotels[0], hotels[1:4]
    stars = "★" * round(best["rating"]) + "☆" * (5 - round(best["rating"]))
    alts = "".join(
        f'<li><span>{_e(h["name"])}</span><span>{_e(h["area"])} · {h["rating"]}★</span>'
        f'<b>{_inr(h["price_per_night_inr"])}</b></li>'
        for h in rest
    )
    return f"""
<div class="tas-card">
  <div class="tas-card-head"><span>🏨 Hotel</span><span class="tas-pill">Best match</span></div>
  <div class="tas-big">{_e(best["name"])}</div>
  <div class="tas-muted">📍 {_e(best["area"])} · <span class="tas-stars">{stars}</span> {best["rating"]}</div>
  <div class="tas-price">{_inr(best["price_per_night_inr"])} <span class="tas-sub">per night · {nights} night(s)</span></div>
  {f'<details><summary>Other options</summary><ul class="tas-list">{alts}</ul></details>' if alts else ""}
</div>"""


def _alerts(alerts: list[dict] | None) -> str:
    if not alerts:
        return ""
    items = "".join(
        f'<div class="tas-alert tas-{"warn" if a.get("severity") == "warning" else "info"}">'
        f'<span class="tas-alert-icon">{ALERT_ICONS.get(a.get("kind"), "ℹ️")}</span>'
        f'<div><b>{_e(str(a.get("kind", "info")).title())}'
        f'{" · " + _e(a["day"]) if a.get("day") else ""}</b><p>{_e(a["message"])}</p></div></div>'
        for a in alerts
    )
    return f'<div class="tas-section"><h4>Weather & local info</h4><div class="tas-alerts">{items}</div></div>'


def _itinerary(days: list[dict] | None) -> str:
    if not days:
        return ""
    cards = []
    for d in days:
        when = date.fromisoformat(str(d["date"]))
        acts = "".join(f"<li>{_e(a)}</li>" for a in d.get("activities", [])) or "<li>Free time to explore</li>"
        cost = f'<span class="tas-pill">{_inr(d.get("est_cost_inr", 0))} pp</span>' if d.get("est_cost_inr") else ""
        cards.append(
            f'<div class="tas-day"><div class="tas-day-head"><div class="tas-day-num">Day {d["day"]}</div>'
            f'<div class="tas-sub">{when:%a, %d %b}</div>{cost}</div><ul>{acts}</ul></div>'
        )
    return f'<div class="tas-section"><h4>Day-by-day itinerary</h4><div class="tas-days">{"".join(cards)}</div></div>'


def _budget(b: dict | None) -> str:
    if not b:
        return ""
    travel = {"train": "Train tickets", "bus": "Bus tickets"}.get(b.get("transport_mode"), "Flights")
    parts = [(travel, b["flight_inr"], "#2563eb"), ("Hotel", b["hotel_inr"], "#7c3aed"),
             ("Activities", b["activities_inr"], "#059669"), ("Food & local travel", b.get("food_transport_inr", 0), "#f59e0b")]
    total = b["total_inr"] or 1
    bar = "".join(f'<span style="width:{v / total * 100:.1f}%;background:{c}" title="{_e(n)}"></span>' for n, v, c in parts if v)
    rows = "".join(
        f'<li><span><i style="background:{c}"></i>{_e(n)}</span><b>{_inr(v)}</b></li>' for n, v, c in parts
    )
    verdict = ""
    if b.get("status") == "WITHIN_BUDGET":
        verdict = f'<div class="tas-verdict tas-ok">Within budget · {_inr(b["difference_inr"])} to spare</div>'
    elif b.get("status") == "OVER_BUDGET":
        verdict = f'<div class="tas-verdict tas-bad">Over budget by {_inr(b["difference_inr"])}</div>'
    tips = "".join(f"<li>{_e(s)}</li>" for s in b.get("suggestions") or [])
    return f"""
<div class="tas-section"><h4>Cost breakdown</h4><div class="tas-card">
  <div class="tas-total"><span>Estimated total</span><b>{_inr(b["total_inr"])}</b></div>
  <div class="tas-bar">{bar}</div>
  <ul class="tas-legend">{rows}</ul>
  {verdict}
  {f'<div class="tas-tips"><b>💡 Ways to save</b><ul>{tips}</ul></div>' if tips else ""}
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
        pills.append(f'<span class="tas-agent tas-{tone}" title="{_e(tip)}">{icon} {_e(label)}'
                     f'{"<small>sim</small>" if r.get("is_mock") else ""}</span>')
    return f'<div class="tas-agents">{"".join(pills)}</div>'


def render_plan(out: dict, request: dict | None = None) -> str:
    """The full dashboard for a planned trip (output of ``service.plan``)."""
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
    html.append(f'<div class="tas-grid">{getting_there}{_hotels(hotels, nights)}</div>')
    html.append(_itinerary(_data(results, "itinerary")))
    html.append(_alerts(_data(results, "weather")))
    html.append(_budget(budget))
    if out.get("answer"):
        html.append('<details class="tas-card tas-summary"><summary>📝 Orchestrator summary (plain text)</summary>'
                    f'<pre>{_e(out["answer"])}</pre></details>')
    return f'<div class="tas-plan">{"".join(html)}</div>'


def chat_reply(out: dict, request: dict | None) -> str:
    """Short chat message; the details live in the dashboard next to the chat."""
    results = out.get("results") or {}
    b = _data(results, "budget")
    where = f"**{request['origin']} → {request['destination']}**" if request else "your trip"
    lines = [f"Your plan for {where} is ready. 🎉"]
    if b:
        lines.append(f"Estimated total: **{_inr(b['total_inr'])}**" + (
            f", within budget with {_inr(b['difference_inr'])} to spare." if b.get("status") == "WITHIN_BUDGET" else
            f", which is {_inr(b['difference_inr'])} over budget." if b.get("status") == "OVER_BUDGET" else "."))
    if out.get("status") == "AWAITING_APPROVAL":
        lines.append("Have a look at the travel options, hotel and day-by-day plan, then press **Approve & book** "
                     "(or type *approve* / *reject*).")
    return "\n\n".join(lines)


def render_booking(out: dict) -> str:
    if out.get("status") == "REJECTED":
        return render_message("Booking cancelled", "Nothing was booked. Change the details and plan again whenever you like.", "neutral")
    b = out.get("booking") or {}
    mode = b.get("mode") or ("flight" if b.get("flight") else None)
    label, icon = MODE_LABELS.get(mode, ("Travel", "🧭"))
    travel = b.get("travel") or b.get("flight") or "—"
    return f"""
<div class="tas-card tas-confirm">
  <div class="tas-confirm-icon">🎉</div>
  <h3>You're all set!</h3>
  <p class="tas-muted">Booking reference</p>
  <div class="tas-ref">{_e(b.get("reference", "—"))}</div>
  <ul class="tas-list">
    <li><span>{icon} {label}</span><b>{_e(travel)}</b></li>
    <li><span>🏨 Hotel</span><b>{_e(b.get("hotel") or "—")}</b></li>
    <li><span>Status</span><b>{_e(b.get("status", ""))}</b></li>
  </ul>
  <p class="tas-sub">This is a demo booking: no payment was taken and no real ticket was issued.</p>
</div>"""


# --------------------------------------------------------------------------
# Gradio wiring
# --------------------------------------------------------------------------
def _new_thread(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _approval_visible(status: str):
    show = status == "AWAITING_APPROVAL"
    return gr.update(visible=show)


def build_demo(agent_app) -> gr.Blocks:
    cities = sorted(CITIES)
    default_start = date.today() + timedelta(days=30)

    def on_plan(thread, origin, destination, start, end, travelers, budget, prefs):
        thread = _new_thread("form")
        try:
            req = TripRequest(origin=origin, destination=destination, start_date=date.fromisoformat(str(start)[:10]),
                              end_date=date.fromisoformat(str(end)[:10]), travelers=int(travelers or 1),
                              budget_inr=float(budget) if budget else None, raw_message=prefs or "")
        except Exception as exc:  # noqa: BLE001 - show validation problems to the user
            msg = str(exc).split("\n")[-1] if "validation" in str(exc) else str(exc)
            return thread, render_message("Please check the trip details", msg, "bad"), render_status("ERROR"), _approval_visible("ERROR")
        out = plan(agent_app, thread, req)
        return thread, render_plan(out, req.model_dump(mode="json")), render_status(out["status"]), _approval_visible(out["status"])

    def on_chat(message, history, thread, dashboard):
        message = (message or "").strip()
        if not message:
            return "", history, thread, dashboard, gr.update(), gr.update()
        thread = thread if thread and thread.startswith("chat-") else _new_thread("chat")
        history = (history or []) + [{"role": "user", "content": message}]
        out = chat(agent_app, thread, message)
        status = out["status"]
        if status == "NEEDS_INFO":
            history.append({"role": "assistant", "content": out["answer"]})
            panel = dashboard
        elif status in ("BOOKED", "REJECTED"):
            history.append({"role": "assistant", "content": "Done! " + ("Your trip is booked." if status == "BOOKED" else "I cancelled the booking.")})
            panel, thread = render_booking(out), _new_thread("chat")
        else:
            req = _request_from_state(agent_app, thread)
            history.append({"role": "assistant", "content": chat_reply(out, req)})
            panel = render_plan(out, req)
        return "", history, thread, panel, render_status(status), _approval_visible(status)

    def on_pick(thread, service_no, history):
        try:
            out = pick(agent_app, thread, (service_no or "").strip())
        except ValueError as exc:
            return render_message("Could not switch", str(exc), "bad"), gr.update(), gr.update(), history
        req = _request_from_state(agent_app, thread)
        best = (_data(out["results"], "transport") or [{}])[0]
        label = MODE_LABELS.get(best.get("mode"), ("travel option", ""))[0].lower()
        b = _data(out["results"], "budget") or {}
        note = (f"Switched to the {label} {best.get('service_no', '')}. "
                f"New estimated total: **{_inr(b.get('total_inr'))}**. Approve when you're happy.")
        history = (history or []) + [{"role": "assistant", "content": note}]
        return render_plan(out, req), render_status(out["status"]), _approval_visible(out["status"]), history

    def on_decide(thread, approved, history):
        try:
            out = decide(agent_app, thread, approved)
        except ValueError as exc:
            return thread, render_message("Nothing to approve", str(exc), "bad"), render_status("ERROR"), _approval_visible("ERROR"), history
        word = "approved" if approved else "rejected"
        history = (history or []) + [{"role": "assistant", "content": f"You {word} the plan. " +
                                      ("Booking confirmed!" if approved else "Nothing was booked.")}]
        return _new_thread("chat"), render_booking(out), render_status(out["status"]), _approval_visible(out["status"]), history

    def on_reset():
        return _new_thread("chat"), [], render_empty(), render_status("READY"), _approval_visible("READY")

    with gr.Blocks(title="Travel Tutor · AI trip planner") as demo:
        thread = gr.State("")
        gr.HTML("""
<div class="tas-header">
  <div>
    <div class="tas-brand">🧳 Travel Tutor</div>
    <p>Seven AI agents compare flights, trains and buses, then plan your hotel, weather checks, day-by-day itinerary and budget.
       Nothing is booked until <b>you</b> approve it.</p>
  </div>
  <div class="tas-flow">Preferences → Flights → Train &amp; bus compare · Hotels · Weather → Itinerary → Budget → <b>Your approval</b> → Book</div>
</div>""")
        with gr.Row(equal_height=False):
            with gr.Column(scale=4, min_width=360, elem_classes="tas-left"):
                with gr.Tabs():
                    with gr.Tab("💬 Chat"):
                        chatbot = gr.Chatbot(
                            height=420, show_label=False, layout="bubble", feedback_options=None, group_consecutive_messages=False,
                            placeholder="**Where to next?**<br>Tell me where you're going, when, for how long, "
                                        "how many people and your budget. I'll ask if anything is missing.",
                        )
                        with gr.Row():
                            box = gr.Textbox(placeholder="Where, when, how long, who and budget…",
                                             show_label=False, scale=5, autofocus=True, container=False)
                            send = gr.Button("Send", variant="primary", scale=1, min_width=80)
                        gr.Examples(EXAMPLES, inputs=box, label="Try an example")
                    with gr.Tab("📝 Form"):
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
                        plan_btn = gr.Button("✨ Plan my trip", variant="primary", size="lg")
                reset = gr.Button("Start over", variant="secondary", size="sm")
            with gr.Column(scale=6, min_width=420, elem_classes="tas-right"):
                with gr.Row(elem_classes="tas-right-head"):
                    gr.HTML("<h3 class='tas-h'>Your trip</h3>")
                    status = gr.HTML(render_status("READY"))
                with gr.Column(visible=False, elem_classes="tas-approval") as approval:
                    gr.HTML("""<div class="tas-approval-text"><b>🔒 Review before booking</b>
<p>All agents have finished. Booking is the only step that commits anything, so it waits for you. Check the plan below, then decide.</p></div>""")
                    with gr.Row():
                        approve_btn = gr.Button("✅ Approve & book", variant="primary")
                        reject_btn = gr.Button("✖ Reject", variant="stop")

                dashboard = gr.HTML(render_empty())
                # Hidden bridge for the Pick buttons inside the dashboard HTML.
                pick_input = gr.Textbox(elem_id="tas-pick-input", elem_classes="tas-hidden", show_label=False,
                                        container=False)
                pick_btn = gr.Button("pick", elem_id="tas-pick-btn", elem_classes="tas-hidden")

        gr.HTML('<div class="tas-footer">Flights, trains, buses and hotels use simulated data · Weather from Open-Meteo · '
                'REST API at <a href="/docs" target="_blank">/docs</a></div>')
        if report := eval_report_markdown():
            with gr.Accordion("📊 How well does it work? Eval report (real numbers, failures included)", open=False):
                gr.Markdown(report)

        loading = dict(fn=lambda: render_status("PLANNING"), outputs=status)
        plan_btn.click(**loading).then(
            on_plan, [thread, origin, dest, start, end, travelers, budget, prefs], [thread, dashboard, status, approval])
        for trigger in (box.submit, send.click):
            trigger(**loading).then(on_chat, [box, chatbot, thread, dashboard],
                                    [box, chatbot, thread, dashboard, status, approval])
        pick_btn.click(**loading).then(on_pick, [thread, pick_input, chatbot], [dashboard, status, approval, chatbot])
        approve_btn.click(lambda t, h: on_decide(t, True, h), [thread, chatbot], [thread, dashboard, status, approval, chatbot])
        reject_btn.click(lambda t, h: on_decide(t, False, h), [thread, chatbot], [thread, dashboard, status, approval, chatbot])
        reset.click(on_reset, None, [thread, chatbot, dashboard, status, approval])
    return demo


EVAL_REPORTS = Path(__file__).resolve().parent.parent / "evals" / "reports"


def eval_report_markdown() -> str | None:
    """The latest committed eval report (Gemini run if there is one, else offline), for the demo."""
    for name in ("gemini.md", "offline.md"):
        path = EVAL_REPORTS / name
        if path.exists():
            return path.read_text(encoding="utf-8")
    return None


def _request_from_state(agent_app, thread: str) -> dict | None:
    values = agent_app.get_state({"configurable": {"thread_id": thread}}).values
    req = values.get("request")
    if req is None:
        return None
    return TripRequest.model_validate(req).model_dump(mode="json") if not isinstance(req, TripRequest) else req.model_dump(mode="json")


THEME = gr.themes.Soft(
    primary_hue="indigo", secondary_hue="sky", neutral_hue="slate",
    font=[gr.themes.GoogleFont("Inter"), "ui-sans-serif", "system-ui", "sans-serif"],
    radius_size="lg",
)

CSS = """
.gradio-container { max-width: 1280px !important; margin: 0 auto; }
.tas-header { display:flex; flex-wrap:wrap; gap:12px; justify-content:space-between; align-items:flex-end;
  padding:28px 30px; border-radius:20px; color:#fff;
  background: linear-gradient(120deg,#312e81 0%,#4f46e5 45%,#0ea5e9 100%); box-shadow:0 10px 30px rgba(79,70,229,.25); }
.tas-header, .tas-header * { color:#fff !important; }
.tas-brand { font-size:30px; font-weight:800; letter-spacing:-.02em; }
.tas-header p { margin:6px 0 0; opacity:.92; max-width:640px; font-size:15px; }
.tas-flow { font-size:12.5px; background:rgba(255,255,255,.15); padding:8px 14px; border-radius:999px; backdrop-filter: blur(4px); }
.tas-h { margin:0; font-size:20px; font-weight:700; }
.tas-right-head { align-items:center; justify-content:space-between; }
.tas-status { display:inline-flex; align-items:center; gap:8px; padding:6px 14px; border-radius:999px; font-size:13px; font-weight:600; float:right; }
.tas-dot { width:8px; height:8px; border-radius:50%; background:currentColor; }
.tas-neutral { background:#f1f5f9; color:#475569; } .tas-info { background:#e0f2fe; color:#0369a1; }
.tas-warn { background:#fef3c7; color:#b45309; } .tas-ok { background:#dcfce7; color:#15803d; } .tas-bad { background:#fee2e2; color:#b91c1c; }
.tas-empty { text-align:center; padding:48px 24px; border:2px dashed #c7d2fe; border-radius:20px; background:#f8faff; color:#334155; }
.tas-empty-icon { font-size:46px; } .tas-empty h3 { margin:8px 0 4px; font-size:20px; } .tas-empty p { color:#64748b; max-width:460px; margin:0 auto; }
.tas-steps { display:flex; flex-wrap:wrap; justify-content:center; gap:8px; margin-top:22px; }
.tas-step { display:flex; gap:6px; align-items:center; background:#fff; border:1px solid #e2e8f0; padding:6px 12px; border-radius:999px; font-size:13px; }
.tas-step-hitl { border-color:#a5b4fc; background:#eef2ff; }
.tas-plan { display:flex; flex-direction:column; gap:16px; color:#0f172a; }
.tas-card { background:#fff; border:1px solid #e2e8f0; border-radius:16px; padding:18px; box-shadow:0 1px 3px rgba(15,23,42,.06); }
.tas-hero-card { border-radius:18px; padding:20px 22px; background:linear-gradient(135deg,#eef2ff,#e0f2fe); border:1px solid #c7d2fe; }
.tas-route { display:flex; align-items:center; gap:18px; }
.tas-city { font-size:26px; font-weight:800; letter-spacing:-.02em; color:#1e1b4b; }
.tas-plane { flex:1; text-align:center; color:#4f46e5; font-size:22px; border-bottom:2px dashed #a5b4fc; line-height:1; padding-bottom:6px; }
.tas-facts { display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin-top:16px; }
.tas-facts > div { background:rgba(255,255,255,.75); border-radius:12px; padding:10px 12px; display:flex; flex-direction:column; }
.tas-sub { font-size:12px; color:#64748b; font-weight:500; }
.tas-muted { color:#64748b; }
.tas-agents { display:flex; flex-wrap:wrap; gap:6px; }
.tas-agent { font-size:12.5px; padding:4px 10px; border-radius:999px; font-weight:600; }
.tas-agent small { margin-left:6px; font-size:10px; opacity:.7; text-transform:uppercase; letter-spacing:.05em; }
.tas-grid { display:grid; grid-template-columns:1fr 1fr; gap:16px; }
.tas-card-head { display:flex; justify-content:space-between; align-items:center; font-weight:700; color:#475569; font-size:13px; text-transform:uppercase; letter-spacing:.04em; margin-bottom:8px; }
.tas-pill { background:#eef2ff; color:#4338ca; padding:2px 10px; border-radius:999px; font-size:11.5px; font-weight:700; text-transform:none; letter-spacing:0; }
.tas-big { font-size:19px; font-weight:700; margin-bottom:4px; }
.tas-times { display:flex; align-items:center; gap:10px; margin:12px 0; }
.tas-times > div:not(.tas-line) { display:flex; flex-direction:column; } .tas-times b { font-size:20px; }
.tas-line { flex:1; text-align:center; font-size:12px; color:#64748b; border-bottom:2px solid #e2e8f0; padding-bottom:4px; }
.tas-price { font-size:22px; font-weight:800; color:#4338ca; margin-top:10px; }
.tas-hidden { display:none !important; }
.tas-pick { border:1px solid #a5b4fc; background:#fff; color:#4338ca; font-weight:700; font-size:12px; padding:3px 12px;
  border-radius:999px; cursor:pointer; margin-left:8px; } .tas-pick:hover { background:#4f46e5; color:#fff; }
.tas-list li { align-items:center; }
.tas-chip { display:inline-block; margin-left:8px; padding:1px 8px; border-radius:999px; font-size:11.5px; font-weight:700; }
.tas-why { margin:10px 0 0; padding-left:18px; font-size:13px; color:#334155; } .tas-why li { margin:2px 0; }
.tas-compare { width:100%; border-collapse:collapse !important; border:none !important; margin-top:12px; font-size:13px; }
.tas-compare th, .tas-compare td { border:none !important; white-space:nowrap; background:transparent; }
.tas-compare th { text-align:left; font-weight:600; color:#64748b; font-size:11.5px; padding:4px 6px; border-bottom:1px solid #e2e8f0 !important; }
.tas-compare td { padding:6px; border-bottom:1px solid #f1f5f9 !important; }
.tas-compare td small { display:block; font-size:10.5px; color:#059669; font-weight:600; } .tas-compare tr.tas-picked td { background:#eef2ff; }
.tas-compare td:last-child { color:#4338ca; font-weight:700; font-size:12px; }
.tas-stars { color:#f59e0b; letter-spacing:1px; }
.tas-card details { margin-top:12px; font-size:13.5px; } .tas-card summary { cursor:pointer; color:#4f46e5; font-weight:600; }
.tas-list { list-style:none; padding:0; margin:8px 0 0; }
.tas-list li { display:flex; justify-content:space-between; gap:10px; padding:7px 0; border-top:1px solid #f1f5f9; font-size:13.5px; }
.tas-section h4 { margin:4px 0 10px; font-size:16px; font-weight:700; }
.tas-days { display:grid; grid-template-columns:repeat(auto-fill,minmax(210px,1fr)); gap:12px; }
.tas-day { background:#fff; border:1px solid #e2e8f0; border-left:4px solid #6366f1; border-radius:14px; padding:14px; }
.tas-day-head { display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-bottom:6px; }
.tas-day-num { font-weight:800; color:#4338ca; } .tas-day-head .tas-pill { margin-left:auto; }
.tas-day ul { margin:0; padding-left:18px; font-size:13.5px; } .tas-day li { margin:4px 0; }
.tas-alerts { display:grid; grid-template-columns:repeat(auto-fill,minmax(230px,1fr)); gap:10px; }
.tas-alert { display:flex; gap:10px; padding:12px; border-radius:12px; color:#0f172a; }
.tas-alert.tas-info { background:#f0f9ff; border:1px solid #bae6fd; } .tas-alert.tas-warn { background:#fffbeb; border:1px solid #fde68a; }
.tas-alert-icon { font-size:20px; } .tas-alert p { margin:2px 0 0; font-size:13px; color:#334155; }
.tas-total { display:flex; justify-content:space-between; align-items:baseline; } .tas-total b { font-size:26px; font-weight:800; }
.tas-bar { display:flex; height:12px; border-radius:999px; overflow:hidden; margin:12px 0; background:#f1f5f9; }
.tas-legend { list-style:none; padding:0; margin:0; display:grid; grid-template-columns:1fr 1fr; gap:4px 20px; font-size:13.5px; }
.tas-legend li { display:flex; justify-content:space-between; } .tas-legend i { display:inline-block; width:10px; height:10px; border-radius:3px; margin-right:8px; }
.tas-verdict { margin-top:14px; padding:10px 14px; border-radius:12px; font-weight:700; }
.tas-tips { margin-top:12px; font-size:13.5px; } .tas-tips ul { margin:6px 0 0; padding-left:18px; }
.tas-note p { margin:4px 0 0; }
.tas-summary summary { cursor:pointer; font-weight:600; color:#4f46e5; } .tas-summary pre { white-space:pre-wrap; font-size:13px; margin:10px 0 0; background:#f8fafc; padding:12px; border-radius:10px; }
.tas-confirm { text-align:center; padding:28px; } .tas-confirm h3 { margin:4px 0; font-size:24px; }
.tas-confirm-icon { font-size:44px; } .tas-confirm .tas-list { max-width:360px; margin:14px auto; text-align:left; }
.tas-ref { font-family:ui-monospace,monospace; font-size:24px; font-weight:800; letter-spacing:.08em; color:#4338ca; }
.tas-approval { border:2px solid #a5b4fc; border-radius:16px; padding:14px 16px; background:#eef2ff; gap:10px; }
.tas-approval .html-container { padding:0 !important; } .tas-approval-text { background:transparent; }
.tas-approval-text p { margin:4px 0 0; color:#475569; font-size:13.5px; }
.tas-footer { text-align:center; color:#94a3b8; font-size:12.5px; margin-top:8px; }
@media (max-width: 760px) { .tas-grid, .tas-legend { grid-template-columns:1fr; } .tas-facts { grid-template-columns:1fr 1fr; } }
"""

# The dashboard is designed for a light background; keep it readable when the
# browser prefers dark mode.
FORCE_LIGHT = "() => { document.body.classList.remove('dark'); }"
