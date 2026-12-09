"""Plan / approve helpers shared by the REST API, the Gradio UI and the CLI."""
from __future__ import annotations

from typing import Any

from travel_agents.contracts import AgentResult, TripRequest
from travel_agents.parser import ParsedTrip, parse_message


def plan(app, thread_id: str, request: TripRequest) -> dict[str, Any]:
    config = {"configurable": {"thread_id": thread_id}}
    app.invoke({"request": request, "results": {}}, config=config)
    snap = app.get_state(config)
    values = snap.values
    out = {
        "thread_id": thread_id,
        "answer": values.get("final_answer", ""),
        "results": {k: AgentResult.model_validate(v).model_dump(mode="json") for k, v in values.get("results", {}).items()},
    }
    out["status"] = "AWAITING_APPROVAL" if "book" in (snap.next or ()) else "COMPLETED"
    return out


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
