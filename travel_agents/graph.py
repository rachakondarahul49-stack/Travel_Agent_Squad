"""Orchestrator: wires the agents into a LangGraph workflow.

    START -> preferences -> (flights -> transport | hotels | weather, in parallel)
          -> itinerary -> budget -> respond -> [HUMAN APPROVAL] -> book -> END

* ``transport`` compares the flights with trains and buses and picks one; the
  budget and the booking use that pick, whatever the mode.

* ``book`` is the only sensitive step, so the graph pauses before it
  (``interrupt_before=["book"]``), the same pattern as sir's deployment guide.
* State is checkpointed per ``thread_id``: in memory by default, or in
  Postgres (Supabase) when DATABASE_URL is set.
Owner of this file: Srimannarayana (issue #7) with the TL.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

from travel_agents import llm
from travel_agents.agents import REGISTRY
from travel_agents.agents.transport import from_flight
from travel_agents.contracts import AgentResult, Preferences, Status, TransportOption, TripRequest, TripState

log = logging.getLogger(__name__)


def _merge(left: dict | None, right: dict | None) -> dict:
    return {**(left or {}), **(right or {})}


class GraphState(TypedDict, total=False):
    request: TripRequest
    preferences: Preferences
    results: Annotated[dict[str, AgentResult], _merge]
    final_answer: str
    booking: dict[str, Any]
    language: str  # reply language, e.g. "Hindi" (see i18n.py); English when missing
    fixed_preferences: Preferences | None  # set when the user changed a plan in chat (see service.chat)


def _trip(state: GraphState) -> TripState:
    return TripState(
        request=state["request"],
        preferences=state.get("preferences") or Preferences(),
        results=state.get("results") or {},
    )


def _agent_node(name: str):
    run = REGISTRY[name]

    def node(state: GraphState) -> dict:
        fixed = state.get("fixed_preferences") if name == "preferences" else None
        if fixed is not None:  # the user's earlier preferences with the changes they asked for
            return {"results": {name: AgentResult(agent=name, data=Preferences.model_validate(fixed))},
                    "preferences": Preferences.model_validate(fixed)}
        started = time.perf_counter()
        try:
            result = run(_trip(state))
        except Exception as exc:  # one broken agent must not crash the trip
            log.exception("agent %s failed", name)
            result = AgentResult(agent=name, status=Status.ERROR, errors=[str(exc)])
        log.info("agent %s took %.2fs", name, time.perf_counter() - started)
        update: dict[str, Any] = {"results": {name: result}}
        if name == "preferences" and result.status != Status.ERROR:
            update["preferences"] = result.data
        return update

    node.__name__ = name
    return node


def _hm(minutes: int) -> str:
    return f"{minutes // 60}h {minutes % 60}m"


def travel_label(o: TransportOption) -> str:
    if o.mode == "train":
        return f"{o.service_no} {o.service_name}, {o.travel_class}"
    if o.mode == "bus":
        return f"{o.operator} {o.service_name} ({o.service_no})"
    return f"{o.operator} {o.service_no}, {o.service_name.lower()}"


def summary_text(trip: TripState) -> str:
    """Plain-text answer, also the grounding for Gemini's friendlier reply."""
    req = trip.request
    lines = [f"Trip plan: {req.origin} to {req.destination}, {req.start_date:%d %b} to {req.end_date:%d %b %Y}, "
             f"{req.travelers} traveler(s)."]
    if t := trip.data("transport"):
        lines.append(f"{t[0].mode.title()}: {travel_label(t[0])}, departs {t[0].depart[11:]}, "
                     f"{_hm(t[0].duration_min)}, Rs {t[0].price_inr:,.0f} per person one way"
                     + (" (" + "; ".join(h for h in t[0].highlights if h != "Recommended") + ")."
                        if len(t[0].highlights) > 1 else "."))
        best = {m: next(o for o in t if o.mode == m) for m in ("flight", "train", "bus") if any(o.mode == m for o in t)}
        if len(best) > 1:
            lines.append("Compared: " + ", ".join(
                f"{m} Rs {o.price_inr:,.0f} ({_hm(o.duration_min)})" for m, o in best.items()) + ".")
    elif f := trip.data("flights"):
        stops = "non-stop" if f[0].stops == 0 else f"{f[0].stops} stop"
        lines.append(f"Flight: {f[0].airline} {f[0].flight_no}, departs {f[0].depart[11:]}, "
                     f"{f[0].duration_min // 60}h {f[0].duration_min % 60}m {stops}, Rs {f[0].price_inr:,.0f} per person one way.")
    if h := trip.data("hotels"):
        lines.append(f"Hotel: {h[0].name}, {h[0].area} (rated {h[0].rating}), Rs {h[0].price_per_night_inr:,.0f} per night.")
    for a in trip.data("weather") or []:
        lines.append(f"{a.kind.title()}: {a.message}")
    for d in trip.data("itinerary") or []:
        lines.append(f"Day {d.day} ({d.date:%a %d %b}): " + "; ".join(d.activities))
    if b := trip.data("budget"):
        lines.append(f"Estimated total: Rs {b.total_inr:,.0f} ({b.transport_mode} tickets {b.flight_inr:,.0f}, hotel {b.hotel_inr:,.0f}, "
                     f"activities {b.activities_inr:,.0f}, food and local travel {b.food_transport_inr:,.0f}).")
        if b.status == "OVER_BUDGET":
            lines.append(f"This is Rs {b.difference_inr:,.0f} over your budget.")
        elif b.status == "WITHIN_BUDGET":
            lines.append(f"This is within your budget, with Rs {b.difference_inr:,.0f} to spare.")
        lines += [f"Tip: {s}" for s in b.suggestions]
    problems = [f"{name}: {e}" for name, r in trip.results.items() for e in r.errors if r.status == Status.ERROR]
    if problems:
        lines.append("Could not complete: " + "; ".join(problems))
    lines.append("Reply 'approve' to book this trip, or 'reject' to cancel.")
    return "\n".join(lines)


def respond(state: GraphState) -> dict:
    trip = _trip(state)
    fallback = summary_text(trip)
    language = state.get("language") or "English"
    in_language = "" if language == "English" else (
        f" Write the reply in {language}, using its own script. Keep place, hotel, train and flight names "
        "as they are, and keep the words 'approve' and 'reject' in English.")
    started = time.perf_counter()
    answer = llm.generate(
        "Rewrite this trip plan as a friendly, concise chat reply. Keep every number exactly as given."
        + in_language + "\n\n" + fallback,
        system="You are the orchestrator of a travel planning assistant.",
    )
    log.info("respond took %.2fs", time.perf_counter() - started)
    return {"final_answer": answer or fallback}


def book(state: GraphState) -> dict:
    """SENSITIVE: runs only after a human approves. MOCK booking for now."""
    trip = _trip(state)
    flight, hotel = (trip.data("flights") or [None])[0], (trip.data("hotels") or [None])[0]
    travel = (trip.data("transport") or [None])[0]
    if travel is None and flight is not None:
        travel = from_flight(flight)
    ref = abs(hash((trip.request.origin, trip.request.destination, str(trip.request.start_date)))) % 10**6
    return {"booking": {
        "status": "BOOKED (mock)",
        "reference": f"TAS-{ref:06d}",
        "mode": travel.mode if travel else None,
        "travel": travel_label(travel) if travel else None,
        "flight": travel.service_no if travel and travel.mode == "flight" else None,  # kept for older clients
        "hotel": hotel.name if hotel else None,
    }}


def build_workflow() -> StateGraph:
    g = StateGraph(GraphState)
    for name in REGISTRY:
        g.add_node(name, _agent_node(name))
    g.add_node("respond", respond)
    g.add_node("book", book)

    g.add_edge(START, "preferences")
    for name in ("flights", "hotels", "weather"):
        g.add_edge("preferences", name)
    g.add_edge("flights", "transport")  # compares the flights with trains and buses
    g.add_edge(["transport", "hotels", "weather"], "itinerary")  # waits for all three
    g.add_edge("itinerary", "budget")
    g.add_edge("budget", "respond")
    g.add_edge("respond", "book")
    g.add_edge("book", END)
    return g


def make_serde() -> JsonPlusSerializer:
    """Only our own contract types may be loaded back from a checkpoint."""
    import travel_agents.contracts as c

    allowed = [(c.__name__, n) for n in (
        "TripRequest", "Preferences", "AgentResult", "Status", "FlightOption", "TransportOption",
        "HotelOption", "DayPlan", "Alert", "BudgetReport",
    )]
    return JsonPlusSerializer(allowed_msgpack_modules=allowed)


def make_checkpointer():
    url = os.getenv("DATABASE_URL")
    if not url:
        from langgraph.checkpoint.memory import InMemorySaver

        return InMemorySaver(serde=make_serde())
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg_pool import ConnectionPool

    pool = ConnectionPool(
        conninfo=url,
        max_size=10,
        kwargs={"autocommit": True, "connect_timeout": 15, "prepare_threshold": None},
    )
    saver = PostgresSaver(pool, serde=make_serde())
    saver.setup()
    return saver


def get_app(checkpointer=None):
    return build_workflow().compile(
        checkpointer=checkpointer or make_checkpointer(),
        interrupt_before=["book"],
    )
