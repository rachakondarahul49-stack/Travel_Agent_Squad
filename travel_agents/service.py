"""Plan / approve helpers shared by the REST API, the Gradio UI and the CLI."""
from __future__ import annotations

from typing import Any

from travel_agents.contracts import AgentResult, TripRequest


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
