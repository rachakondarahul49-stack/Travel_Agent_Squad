"""Plan / approve helpers shared by the REST API, the Gradio UI and the CLI."""
from __future__ import annotations

import logging
from typing import Any

from travel_agents import i18n
from travel_agents.contracts import AgentResult, HotelOption, Preferences, TransportOption, TripRequest, TripState
from travel_agents.parser import ParsedTrip, parse_message

log = logging.getLogger(__name__)


def plan(app, thread_id: str, request: TripRequest, language: str | None = None,
         preferences: Preferences | None = None, progress=None) -> dict[str, Any]:
    """Run every agent for ``request``. ``language`` (e.g. "Hindi") is the language of the reply.

    ``preferences`` skips the preferences agent and uses these instead (a plan the user changed in chat).
    """
    config = {"configurable": {"thread_id": thread_id}}
    inputs: dict[str, Any] = {"request": request, "results": {}, "fixed_preferences": preferences}
    if language:
        inputs["language"] = i18n.normalize(language)
    # durability="exit": save the checkpoint once, when the run pauses before "book", instead of
    # after every agent (each save is a round trip to Postgres).
    for update in app.stream(inputs, config=config, stream_mode="updates", durability="exit"):
        if progress is not None:
            for node in update:
                try:
                    progress(node)
                except Exception:  # noqa: BLE001 - progress display must never break planning
                    pass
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
    if service_no.startswith("hotel:"):
        return _pick_hotel(app, config, values, results, service_no[len("hotel:"):])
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


def _replan_budget(app, config, values, results, changed: dict[str, AgentResult]) -> None:
    from travel_agents.agents import budget
    from travel_agents.graph import respond

    results.update(changed)
    trip = TripState(request=values["request"], preferences=values.get("preferences") or Preferences(), results=results)
    results["budget"] = budget.run(trip)
    update = {"results": {**changed, "budget": results["budget"]}}
    update.update(respond({**values, "results": results}))
    app.update_state(config, update, as_node="respond")  # still waits before "book"


def _pick_hotel(app, config, values, results, name: str) -> dict[str, Any]:
    """Make the hotel called ``name`` (one of the plan's options) the plan's hotel."""
    hotels_result = results.get("hotels")
    hotels = [HotelOption.model_validate(h) for h in (hotels_result.data or [])] if hotels_result else []
    chosen = next((h for h in hotels if h.name.lower() == name.strip().lower()), None)
    if chosen is None:
        raise ValueError(f"No hotel {name!r} in this plan.")
    hotels = [chosen] + [h for h in hotels if h is not chosen]
    _replan_budget(app, config, values, results, {"hotels": hotels_result.model_copy(update={"data": hotels})})
    return _snapshot(app, config["configurable"]["thread_id"])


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
         store=None, progress=None) -> dict[str, Any]:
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
    if current is not None and thread_id not in _partial:
        return _change_plan(app, thread_id, snap, current, message, language, progress)

    known = _partial.get(thread_id)
    req, missing, parsed = parse_message(message, known=known)
    history = (_said.get(thread_id) or []) + [message]
    if req is None:
        _partial[thread_id], _said[thread_id] = parsed, history
        questions = [i18n.question(m, language) for m in missing]
        return {"thread_id": thread_id, "status": "NEEDS_INFO", "answer": " ".join(questions), "missing": missing}
    _partial.pop(thread_id, None)
    _said.pop(thread_id, None)
    req.raw_message = " ".join(history)  # preferences may have been said in an earlier turn
    out = plan(app, thread_id, req, language=language, progress=progress)
    out["changed"] = False
    return out


# --------------------------------------------------------------------------
# Changing a plan from the chat ("make it 3 days", "veg food", "go by train", "pick Ginger")
# --------------------------------------------------------------------------
_LIST_FIELDS = ("interests", "avoid", "hotel_amenities")


def preference_changes(message: str, request: TripRequest) -> dict[str, Any]:
    """The preferences this message itself asks for (fields that differ from the defaults)."""
    from travel_agents.agents import preferences as prefs_agent

    said = prefs_agent.run(TripState(request=request.model_copy(update={"raw_message": message}))).data
    said = Preferences.model_validate(said) if said is not None else Preferences()
    default = Preferences()
    return {k: getattr(said, k) for k in Preferences.model_fields if getattr(said, k) != getattr(default, k)}


def merge_preferences(old: Preferences, changes: dict[str, Any]) -> Preferences:
    new = old.model_copy(deep=True)
    for k, v in changes.items():
        if k in _LIST_FIELDS:
            setattr(new, k, list(dict.fromkeys(getattr(new, k) + list(v))))
        else:
            setattr(new, k, v)
    added_avoid, added_interest = set(changes.get("avoid", [])), set(changes.get("interests", []))
    new.interests = [i for i in new.interests if i not in added_avoid]
    new.avoid = [a for a in new.avoid if a not in added_interest]
    return new


def describe_changes(old: TripRequest, new: TripRequest, old_p: Preferences, new_p: Preferences) -> list[str]:
    """Short English notes on what changed, shown to the user."""
    notes = []
    if new.origin != old.origin:
        notes.append(f"from {new.origin}")
    if new.destination != old.destination:
        notes.append(f"to {new.destination}")
    if (new.start_date, new.end_date) != (old.start_date, old.end_date):
        days = (new.end_date - new.start_date).days + 1
        notes.append(f"{new.start_date:%d %b} – {new.end_date:%d %b} ({days} day{'s' if days != 1 else ''})")
    if new.travelers != old.travelers:
        notes.append(f"{new.travelers} traveler(s)")
    if new.budget_inr != old.budget_inr:
        notes.append(f"budget ₹{new.budget_inr:,.0f}" if new.budget_inr else "no budget")
    if new_p.food != old_p.food:
        notes.append(f"{new_p.food or 'any'} food")
    if new_p.hotel_class != old_p.hotel_class:
        notes.append(f"{new_p.hotel_class} hotel")
    if new_p.pace != old_p.pace:
        notes.append(f"{new_p.pace} pace")
    if new_p.travel_mode != old_p.travel_mode:
        notes.append("any way to travel" if new_p.travel_mode == "any" else f"by {new_p.travel_mode}")
    if new_p.nonstop_only != old_p.nonstop_only:
        notes.append("non-stop flights only" if new_p.nonstop_only else "flights with stops allowed")
    notes += [f"more {i}" for i in new_p.interests if i not in old_p.interests]
    notes += [f"no {a}" for a in new_p.avoid if a not in old_p.avoid]
    notes += [f"hotel with {a}" for a in new_p.hotel_amenities if a not in old_p.hotel_amenities]
    return notes


_GENERIC = {"hotel", "hotels", "resort", "stay", "inn", "the", "and", "residency", "suites", "grand"}


def _hotel_named(values: dict[str, Any], message: str) -> str | None:
    """Name of another hotel in the plan that the message asks for, e.g. "change hotel to Ginger"."""
    r = (values.get("results") or {}).get("hotels")
    if r is None:
        return None
    hotels = AgentResult.model_validate(r).data or []
    text = message.lower()
    for h in hotels[1:]:
        name = (h["name"] if isinstance(h, dict) else h.name)
        if name.lower() in text:
            return name
    if any(w in text for w in ("hotel", "stay", "room")):
        for h in hotels[1:]:
            name = (h["name"] if isinstance(h, dict) else h.name)
            words = [w for w in name.lower().replace("-", " ").split() if len(w) >= 4 and w not in _GENERIC]
            if words and words[0] in text:
                return name
    return None


def _change_plan(app, thread_id: str, snap, current: TripRequest, message: str, language: str | None,
                 progress=None) -> dict[str, Any]:
    """Apply what the message asks to the plan on this thread; keep everything else."""
    values = snap.values or {}
    waiting = "book" in (snap.next or ())
    hotel = _hotel_named(values, message) if waiting else None
    old_p = Preferences.model_validate(values.get("preferences") or {})
    known = ParsedTrip(origin=current.origin, destination=current.destination, start_date=current.start_date,
                       end_date=current.end_date, travelers=current.travelers, budget_inr=current.budget_inr)
    req, missing, _ = parse_message(message, known=known)
    if req is None:  # e.g. an end date before the start date
        return {"thread_id": thread_id, "status": "NEEDS_INFO", "answer": " ".join(i18n.question(m, language) for m in missing),
                "missing": missing}
    new_p = merge_preferences(old_p, preference_changes(message, req))
    changes = describe_changes(current, req, old_p, new_p)
    if hotel and not changes:
        out = pick(app, thread_id, "hotel:" + hotel)
        out.update(changed=True, changes=[f"hotel: {hotel}"])
        return out
    if not changes:
        return {"thread_id": thread_id, "status": "NEEDS_INFO", "answer": i18n.t("no_change", language), "missing": []}
    req.raw_message = (current.raw_message + " " + message).strip()
    out = plan(app, thread_id, req, language=language, preferences=new_p, progress=progress)
    out.update(changed=True, changes=changes)
    return out
