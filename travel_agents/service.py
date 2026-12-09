"""Plan / approve helpers shared by the REST API, the Gradio UI and the CLI."""
from __future__ import annotations

from typing import Any

from travel_agents.contracts import AgentResult, Preferences, TransportOption, TripRequest, TripState
from travel_agents.parser import ParsedTrip, parse_message


def plan(app, thread_id: str, request: TripRequest) -> dict[str, Any]:
    config = {"configurable": {"thread_id": thread_id}}
    app.invoke({"request": request, "results": {}}, config=config)
    return _snapshot(app, thread_id)


def _snapshot(app, thread_id: str) -> dict[str, Any]:
    snap = app.get_state({"configurable": {"thread_id": thread_id}})
    values = snap.values
    out = {
        "thread_id": thread_id,
        "answer": values.get("final_answer", ""),
        "results": {k: AgentResult.model_validate(v).model_dump(mode="json") for k, v in values.get("results", {}).items()},
    }
    out["status"] = "AWAITING_APPROVAL" if "book" in (snap.next or ()) else "COMPLETED"
    return out


def pick(app, thread_id: str, service_no: str) -> dict[str, Any]:
    """Switch the plan to another flight, train or bus before it is approved.

    The chosen option moves to the top of the transport results, the budget is
    recalculated and the summary rewritten. The plan stays paused before
    ``book``, so the user still has to approve it.
    """
    from travel_agents.agents import budget
    from travel_agents.graph import respond

    config = {"configurable": {"thread_id": thread_id}}
    snap = app.get_state(config)
    if "book" not in (snap.next or ()):
        raise ValueError("No plan is waiting for approval on this thread.")
    values = snap.values
    results = {k: AgentResult.model_validate(v) for k, v in values.get("results", {}).items()}
    transport = results.get("transport")
    options = [TransportOption.model_validate(o) for o in (transport.data or [])] if transport else []
    chosen = next((o for o in options if o.service_no == service_no), None)
    if chosen is None:
        raise ValueError(f"No travel option {service_no!r} in this plan.")

    for o in options:
        o.highlights = [h for h in o.highlights if h != "Your pick"]
    if "Recommended" not in chosen.highlights:
        chosen.highlights.insert(0, "Your pick")
    options = [chosen] + [o for o in options if o is not chosen]
    results["transport"] = transport.model_copy(update={"data": options})

    trip = TripState(request=values["request"], preferences=values.get("preferences") or Preferences(), results=results)
    results["budget"] = budget.run(trip)
    update = {"results": {"transport": results["transport"], "budget": results["budget"]}}
    update.update(respond({**values, "results": results}))
    app.update_state(config, update, as_node="respond")  # still waits before "book"
    return _snapshot(app, thread_id)


def decide(app, thread_id: str, approved: bool) -> dict[str, Any]:
    config = {"configurable": {"thread_id": thread_id}}
    snap = app.get_state(config)
    if "book" not in (snap.next or ()):
        raise ValueError("No booking is waiting for approval on this thread.")
    if not approved:
        app.update_state(config, {"booking": {"status": "REJECTED"}}, as_node="book")
        return {"thread_id": thread_id, "status": "REJECTED"}
    values = app.invoke(None, config=config)
    return {"thread_id": thread_id, "status": "BOOKED", "booking": values.get("booking")}


# Partial trip details per chat thread, so the user can answer follow-up questions.
_partial: dict[str, ParsedTrip] = {}
_said: dict[str, list[str]] = {}

_QUESTIONS = {
    "origin": "Which city are you travelling from?",
    "destination": "Where would you like to go?",
    "start_date": "When do you want to start the trip (for example 10 Jan)?",
}


def chat(app, thread_id: str, message: str) -> dict[str, Any]:
    """One chat turn: approve/reject a pending booking, or parse and plan."""
    text = message.strip().lower()
    snap = app.get_state({"configurable": {"thread_id": thread_id}})
    if "book" in (snap.next or ()) and text in ("approve", "yes", "book", "book it", "confirm", "reject", "no", "cancel"):
        return decide(app, thread_id, approved=text in ("approve", "yes", "book", "book it", "confirm"))

    req, missing, parsed = parse_message(message, known=_partial.get(thread_id))
    history = _said.setdefault(thread_id, []) + [message]
    if req is None:
        _partial[thread_id], _said[thread_id] = parsed, history
        questions = [_QUESTIONS.get(m, m) for m in missing]
        return {"thread_id": thread_id, "status": "NEEDS_INFO", "answer": " ".join(questions), "missing": missing}
    _partial.pop(thread_id, None)
    _said.pop(thread_id, None)
    req.raw_message = " ".join(history)  # preferences may have been said in an earlier turn
    return plan(app, thread_id, req)
