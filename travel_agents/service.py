"""Plan / approve helpers shared by the REST API, the Gradio UI and the CLI."""
from __future__ import annotations

import logging
from typing import Any

from travel_agents import i18n
from travel_agents.contracts import AgentResult, Preferences, TransportOption, TripRequest, TripState
from travel_agents.parser import ParsedTrip, parse_message

log = logging.getLogger(__name__)


def plan(app, thread_id: str, request: TripRequest, language: str | None = None) -> dict[str, Any]:
    """Run every agent for ``request``. ``language`` (e.g. "Hindi") is the language of the reply."""
    config = {"configurable": {"thread_id": thread_id}}
    inputs: dict[str, Any] = {"request": request, "results": {}}
    if language:
        inputs["language"] = i18n.normalize(language)
    app.invoke(inputs, config=config)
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


def decide(app, thread_id: str, approved: bool, user: str | None = None, store=None) -> dict[str, Any]:
    """Approve (book) or reject the plan waiting on this thread.

    When ``user`` and ``store`` (a ``userdata.UserData``) are given, a booking is
    saved to that user's booking history.
    """
    config = {"configurable": {"thread_id": thread_id}}
    snap = app.get_state(config)
    if "book" not in (snap.next or ()):
        raise ValueError("No booking is waiting for approval on this thread.")
    if not approved:
        app.update_state(config, {"booking": {"status": "REJECTED"}}, as_node="book")
        return {"thread_id": thread_id, "status": "REJECTED"}
    values = app.invoke(None, config=config)
    if user and store is not None:
        try:
            store.add_booking(user, booking_record(values))
        except Exception:  # noqa: BLE001 - the booking itself worked; history is best effort
            log.exception("could not save booking history")
    return {"thread_id": thread_id, "status": "BOOKED", "booking": values.get("booking")}


def booking_record(values: dict[str, Any]) -> dict[str, Any]:
    """What the booking history keeps about one booked trip."""
    req = values["request"]
    req = req if isinstance(req, TripRequest) else TripRequest.model_validate(req)
    total = None
    if (budget := (values.get("results") or {}).get("budget")) is not None:
        data = AgentResult.model_validate(budget).data
        total = (data.model_dump() if hasattr(data, "model_dump") else data or {}).get("total_inr")
    booking = values.get("booking") or {}
    return {
        "reference": booking.get("reference"),
        "origin": req.origin, "destination": req.destination,
        "start_date": req.start_date.isoformat(), "end_date": req.end_date.isoformat(),
        "travelers": req.travelers, "mode": booking.get("mode"), "travel": booking.get("travel"),
        "hotel": booking.get("hotel"), "total_inr": total,
    }


# Partial trip details per chat thread, so the user can answer follow-up questions.
_partial: dict[str, ParsedTrip] = {}
_said: dict[str, list[str]] = {}



def _editable_request(values: dict[str, Any]) -> TripRequest | None:
    """The trip already planned on this thread, if the user can still change it."""
    req = values.get("request")
    if req is None or str((values.get("booking") or {}).get("status", "")).startswith("BOOKED"):
        return None
    return req if isinstance(req, TripRequest) else TripRequest.model_validate(req)


def chat(app, thread_id: str, message: str, language: str | None = None, user: str | None = None,
         store=None) -> dict[str, Any]:
    """One chat turn: approve/reject a pending booking, change the current plan, or parse and plan.

    Once a plan exists on the thread, a message such as "change it to 3 days" or
    "make it 2 people" changes that plan: everything the message does not mention
    (cities, dates, travelers, budget, preferences) is kept.
    """
    text = message.strip().lower().rstrip(".!")
    snap = app.get_state({"configurable": {"thread_id": thread_id}})
    if "book" in (snap.next or ()) and text in ("approve", "yes", "book", "book it", "confirm", "reject", "no", "cancel"):
        return decide(app, thread_id, approved=text in ("approve", "yes", "book", "book it", "confirm"), user=user, store=store)

    current = _editable_request(snap.values or {})
    known = _partial.get(thread_id)
    if known is None and current is not None:
        known = ParsedTrip(origin=current.origin, destination=current.destination, start_date=current.start_date,
                           end_date=current.end_date, travelers=current.travelers, budget_inr=current.budget_inr)
    req, missing, parsed = parse_message(message, known=known)
    earlier = _said.get(thread_id) or ([current.raw_message] if current is not None and current.raw_message else [])
    history = earlier + [message]
    if req is None:
        _partial[thread_id], _said[thread_id] = parsed, history
        questions = [i18n.question(m, language) for m in missing]
        return {"thread_id": thread_id, "status": "NEEDS_INFO", "answer": " ".join(questions), "missing": missing}
    _partial.pop(thread_id, None)
    _said.pop(thread_id, None)
    req.raw_message = " ".join(history)  # preferences may have been said in an earlier turn
    out = plan(app, thread_id, req, language=language)
    out["changed"] = current is not None
    return out
