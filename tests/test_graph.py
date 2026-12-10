import pytest
from travel_agents.contracts import AgentResult
from travel_agents.graph import get_app, make_checkpointer
from travel_agents.service import decide, plan


@pytest.fixture
def app():
    return get_app(make_checkpointer())


def test_plan_runs_all_agents_and_pauses_before_booking(app, request_goa):
    out = plan(app, "t1", request_goa)
    assert out["status"] == "AWAITING_APPROVAL"
    assert set(out["results"]) == {"preferences", "flights", "transport", "hotels", "weather", "itinerary",
                                     "budget"}
    assert "Goa" in out["answer"]


def test_approve_books(app, request_goa):
    plan(app, "t2", request_goa)
    out = decide(app, "t2", approved=True)
    booking = out["booking"]
    assert out["status"] == "BOOKED" and booking["mode"] in ("flight", "train", "bus") and booking["travel"]
    # The booked travel is the option the plan recommended, whatever the mode.
    picked = AgentResult.model_validate(app.get_state({"configurable": {"thread_id": "t2"}}).values["results"]["transport"])
    assert picked.data[0]["service_no"] in booking["travel"]
    assert (booking["flight"] is not None) == (booking["mode"] == "flight")


def test_reject_does_not_book(app, request_goa):
    plan(app, "t3", request_goa)
    assert decide(app, "t3", approved=False)["status"] == "REJECTED"
    with pytest.raises(ValueError):
        decide(app, "t3", approved=True)


def test_broken_agent_does_not_crash(app, request_goa, monkeypatch):
    from travel_agents import agents

    def boom(state):
        raise RuntimeError("API down")

    monkeypatch.setitem(agents.REGISTRY, "weather", boom)
    out = plan(get_app(make_checkpointer()), "t4", request_goa)
    assert out["results"]["weather"]["status"] == "error"
    assert out["status"] == "AWAITING_APPROVAL"


def test_chat_asks_then_plans_then_books(app):
    from travel_agents.service import chat

    out = chat(app, "c1", "Relaxed veg trip to Goa, love beaches, 2 people, budget 40k")
    assert out["status"] == "NEEDS_INFO" and set(out["missing"]) == {"origin", "start_date"}
    out = chat(app, "c1", "from Hyderabad on 10 Jan for 3 days")
    assert out["status"] == "AWAITING_APPROVAL"
    assert out["results"]["preferences"]["data"]["food"] == "veg"  # said in the first turn
    assert chat(app, "c1", "approve")["status"] == "BOOKED"


def test_chat_reject(app):
    from travel_agents.service import chat

    chat(app, "c2", "Delhi to Jaipur 2027-01-20 for 2 days")
    assert chat(app, "c2", "reject")["status"] == "REJECTED"


def test_chat_by_train_plans_and_books_a_train(app):
    from travel_agents.service import chat

    out = chat(app, "c3", "Chennai to Bengaluru on 6 Mar 2027 for 2 days, 3 friends, budget 15k, by train")
    assert out["status"] == "AWAITING_APPROVAL"
    assert out["results"]["preferences"]["data"]["travel_mode"] == "train"
    assert out["results"]["transport"]["data"][0]["mode"] == "train"
    assert out["results"]["budget"]["data"]["transport_mode"] == "train"
    assert "Train:" in out["answer"]
    booked = chat(app, "c3", "approve")
    assert booked["status"] == "BOOKED" and booked["booking"]["mode"] == "train"


def test_pick_switches_mode_updates_budget_and_still_needs_approval(app, request_goa):
    from travel_agents.service import pick

    out = plan(app, "p1", request_goa)
    options = out["results"]["transport"]["data"]
    other = next(o for o in options if o["mode"] != options[0]["mode"])
    switched = pick(app, "p1", other["service_no"])
    assert switched["status"] == "AWAITING_APPROVAL"  # picking never books
    top = switched["results"]["transport"]["data"][0]
    assert top["service_no"] == other["service_no"] and "Your pick" in top["highlights"]
    assert len(switched["results"]["transport"]["data"]) == len(options)  # nothing lost, only reordered
    b = switched["results"]["budget"]["data"]
    assert b["transport_mode"] == other["mode"] and b["flight_inr"] == other["price_inr"] * 2 * request_goa.travelers
    assert other["service_no"] in switched["answer"]
    booking = decide(app, "p1", approved=True)["booking"]
    assert booking["mode"] == other["mode"] and other["service_no"] in booking["travel"]


def test_pick_back_to_recommended_clears_your_pick(app, request_goa):
    from travel_agents.service import pick

    options = plan(app, "p2", request_goa)["results"]["transport"]["data"]
    pick(app, "p2", options[1]["service_no"])
    back = pick(app, "p2", options[0]["service_no"])["results"]["transport"]["data"]
    assert back[0]["service_no"] == options[0]["service_no"]
    assert not any("Your pick" in o["highlights"] for o in back)


def test_pick_rejects_unknown_option_and_finished_plans(app, request_goa):
    from travel_agents.service import pick

    plan(app, "p3", request_goa)
    with pytest.raises(ValueError):
        pick(app, "p3", "NOPE-1")
    first = app.get_state({"configurable": {"thread_id": "p3"}}).values["results"]["transport"]
    decide(app, "p3", approved=True)
    with pytest.raises(ValueError):
        pick(app, "p3", AgentResult.model_validate(first).data[0]["service_no"])


def test_chat_changes_the_current_plan_instead_of_starting_over(app):
    from travel_agents.service import chat

    out = chat(app, "m1", "Bengaluru to Jaipur on 14 Mar 2027 for 5 days, family of 4, veg, budget 90k")
    assert out["status"] == "AWAITING_APPROVAL" and not out["changed"]
    out = chat(app, "m1", "change it to 3 days")
    assert out["status"] == "AWAITING_APPROVAL" and out["changed"]
    req = app.get_state({"configurable": {"thread_id": "m1"}}).values["request"]
    assert (req.origin, req.destination, req.travelers, req.budget_inr) == ("Bengaluru", "Jaipur", 4, 90000)
    assert (req.end_date - req.start_date).days == 2
    assert len(out["results"]["itinerary"]["data"]) == 3
    assert out["results"]["preferences"]["data"]["food"] == "veg"  # said before the change
    assert chat(app, "m1", "approve")["status"] == "BOOKED"


def test_change_after_reject_replans(app):
    from travel_agents.service import chat

    chat(app, "m2", "Delhi to Jaipur 2027-01-20 for 2 days")
    chat(app, "m2", "reject")
    out = chat(app, "m2", "make it 3 people")
    assert out["status"] == "AWAITING_APPROVAL" and out["changed"]
    assert app.get_state({"configurable": {"thread_id": "m2"}}).values["request"].travelers == 3


def test_reply_language_reaches_gemini(app, request_goa, monkeypatch):
    prompts = []
    monkeypatch.setattr("travel_agents.llm.generate", lambda prompt, **k: prompts.append(prompt) or None)
    out = plan(app, "lang-1", request_goa, language="Hindi")
    assert any("in Hindi" in p for p in prompts) and "Goa" in out["answer"]  # English fallback without a key


def test_booking_saved_to_history(app, request_goa, tmp_path):
    from travel_agents.userdata import UserData

    store = UserData(None, str(tmp_path / "u.sqlite3"))
    plan(app, "h1", request_goa)
    booked = decide(app, "h1", approved=True, user="asha", store=store)["booking"]
    plan(app, "h2", request_goa)
    decide(app, "h2", approved=False, user="asha", store=store)  # rejected: not in the history
    history = store.bookings("asha")
    assert [b["reference"] for b in history] == [booked["reference"]]
    assert history[0]["origin"] == "Hyderabad" and history[0]["travelers"] == 2
    assert store.bookings("ravi") == []
    assert store.language("asha") == "English" and store.set_language("asha", "తెలుగు (Telugu)") == "Telugu"
    assert store.language("asha") == "Telugu"


def _top(out, agent):
    return out["results"][agent]["data"][0]


def test_chat_changes_anything_the_user_asks(app):
    from travel_agents.service import chat

    out = chat(app, "e1", "Hyderabad to Goa on 10 Jan 2027 for 3 days, 2 people, budget 40k, love beaches")
    assert out["status"] == "AWAITING_APPROVAL"
    prefs = lambda o: o["results"]["preferences"]["data"]  # noqa: E731

    out = chat(app, "e1", "make it vegetarian")
    assert prefs(out)["food"] == "veg" and "beach" in prefs(out)["interests"] and out["changes"] == ["veg food"]
    out = chat(app, "e1", "switch to train")
    assert prefs(out)["travel_mode"] == "train" and _top(out, "transport")["mode"] == "train"
    assert prefs(out)["food"] == "veg"  # earlier change kept
    out = chat(app, "e1", "luxury hotel please")
    assert prefs(out)["hotel_class"] == "luxury" and "luxury hotel" in out["changes"]
    out = chat(app, "e1", "skip beaches, add history")
    assert "beach" in prefs(out)["avoid"] and "history" in prefs(out)["interests"] and "beach" not in prefs(out)["interests"]
    out = chat(app, "e1", "change destination to Jaipur, budget 80k")
    req = app.get_state({"configurable": {"thread_id": "e1"}}).values["request"]
    assert (req.origin, req.destination, req.budget_inr, req.travelers) == ("Hyderabad", "Jaipur", 80000, 2)
    assert out["changes"] == ["to Jaipur", "budget ₹80,000"]


def test_chat_picks_a_hotel_by_name(app):
    from travel_agents.service import chat

    out = chat(app, "e2", "Hyderabad to Goa on 10 Jan 2027 for 3 days, 2 people")
    other = out["results"]["hotels"]["data"][1]["name"]
    out = chat(app, "e2", f"change the hotel to {other}")
    assert _top(out, "hotels")["name"] == other and out["changes"] == [f"hotel: {other}"]
    assert out["status"] == "AWAITING_APPROVAL"
    assert chat(app, "e2", "approve")["booking"]["hotel"] == other


def test_chat_says_when_it_cannot_tell_what_to_change(app):
    from travel_agents.service import chat

    chat(app, "e3", "Delhi to Jaipur on 20 Feb 2027 for 2 days")
    out = chat(app, "e3", "hmm looks nice", language="Hindi")
    assert out["status"] == "NEEDS_INFO" and "बदल" in out["answer"]
    assert "book" in app.get_state({"configurable": {"thread_id": "e3"}}).next  # plan still waiting


def test_plan_reports_each_agent_as_it_finishes(app, request_goa):
    seen = []
    out = plan(app, "prog-1", request_goa, progress=seen.append)
    assert out["status"] == "AWAITING_APPROVAL"
    assert {"preferences", "flights", "transport", "hotels", "weather", "itinerary", "budget", "respond"} <= set(seen)
    assert seen.index("budget") < seen.index("respond")


def test_complete_english_request_skips_gemini_parse(monkeypatch):
    from travel_agents.parser import parse_message

    calls = []
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr("travel_agents.llm.generate_json", lambda *a, **k: calls.append(a) or None)
    req, _, _ = parse_message("Hyderabad to Goa on 10 Jan for 3 days, 2 people")
    assert req.destination == "Goa" and calls == []
    parse_message("गोवा जाना है 10 जनवरी को")  # not plain English: Gemini is asked
    assert len(calls) == 1


def test_vector_search_is_cached(monkeypatch):
    from travel_agents import rag

    calls = []
    r = rag.PgVectorRetriever("postgresql://unused")
    r._cache.clear()
    monkeypatch.setattr(r, "_search", lambda city, query, k: calls.append(query) or [rag.all_docs()[0]])
    assert r.search("Goa", "beach", 8) == r.search("Goa", "beach", 8) and calls == ["beach"]
