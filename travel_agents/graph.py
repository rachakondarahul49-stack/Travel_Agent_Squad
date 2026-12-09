"""Orchestrator: wires the agents into a LangGraph workflow.

    START -> preferences -> (flights | hotels | weather, in parallel)
          -> itinerary -> budget -> respond -> [HUMAN APPROVAL] -> book -> END

* ``book`` is the only sensitive step, so the graph pauses before it
  (``interrupt_before=["book"]``), the same pattern as sir's deployment guide.
* State is checkpointed per ``thread_id``: in memory by default, or in
  Postgres (Supabase) when DATABASE_URL is set.
Owner of this file: Srimannarayana (issue #7) with the TL.
"""
from __future__ import annotations

import logging
import os
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

from travel_agents import llm
from travel_agents.agents import REGISTRY
from travel_agents.contracts import AgentResult, Preferences, Status, TripRequest, TripState

log = logging.getLogger(__name__)


def _merge(left: dict | None, right: dict | None) -> dict:
    return {**(left or {}), **(right or {})}


class GraphState(TypedDict, total=False):
    request: TripRequest
    preferences: Preferences
    results: Annotated[dict[str, AgentResult], _merge]
    final_answer: str
    booking: dict[str, Any]


def _trip(state: GraphState) -> TripState:
    return TripState(
        request=state["request"],
        preferences=state.get("preferences") or Preferences(),
        results=state.get("results") or {},
    )


def _agent_node(name: str):
    run = REGISTRY[name]

    def node(state: GraphState) -> dict:
        try:
            result = run(_trip(state))
        except Exception as exc:  # one broken agent must not crash the trip
            log.exception("agent %s failed", name)
            result = AgentResult(agent=name, status=Status.ERROR, errors=[str(exc)])
        update: dict[str, Any] = {"results": {name: result}}
        if name == "preferences" and result.status != Status.ERROR:
            update["preferences"] = result.data
        return update

    node.__name__ = name
    return node


def summary_text(trip: TripState) -> str:
    """Plain-text answer used when Gemini is not available."""
    req = trip.request
    lines = [f"Trip plan: {req.origin} to {req.destination}, {req.start_date} to {req.end_date}, {req.travelers} traveler(s)."]
    if f := trip.data("flights"):
        lines.append(f"Flight: {f[0].airline} {f[0].flight_no}, Rs {f[0].price_inr:,.0f} per person one way.")
    if h := trip.data("hotels"):
        lines.append(f"Hotel: {h[0].name} ({h[0].rating} stars), Rs {h[0].price_per_night_inr:,.0f} per night.")
    for a in trip.data("weather") or []:
        lines.append(f"Note: {a.message}")
    for d in trip.data("itinerary") or []:
        lines.append(f"Day {d.day}: " + "; ".join(d.activities))
    if b := trip.data("budget"):
        lines.append(f"Estimated total: Rs {b.total_inr:,.0f} ({b.status.replace('_', ' ').lower()}).")
        lines += [f"Tip: {s}" for s in b.suggestions]
    return "\n".join(lines)


def respond(state: GraphState) -> dict:
    trip = _trip(state)
    fallback = summary_text(trip)
    answer = llm.generate(
        "Rewrite this trip plan as a friendly, concise chat reply. Keep every number exactly as given.\n\n" + fallback,
        system="You are the orchestrator of a travel planning assistant.",
    )
    return {"final_answer": answer or fallback}


def book(state: GraphState) -> dict:
    """SENSITIVE: runs only after a human approves. MOCK booking for now."""
    trip = _trip(state)
    flight, hotel = (trip.data("flights") or [None])[0], (trip.data("hotels") or [None])[0]
    return {"booking": {
        "status": "BOOKED (mock)",
        "flight": flight.flight_no if flight else None,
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
    g.add_edge(["flights", "hotels", "weather"], "itinerary")  # waits for all three
    g.add_edge("itinerary", "budget")
    g.add_edge("budget", "respond")
    g.add_edge("respond", "book")
    g.add_edge("book", END)
    return g


def make_serde() -> JsonPlusSerializer:
    """Only our own contract types may be loaded back from a checkpoint."""
    import travel_agents.contracts as c

    allowed = [(c.__name__, n) for n in (
        "TripRequest", "Preferences", "AgentResult", "Status", "FlightOption",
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
