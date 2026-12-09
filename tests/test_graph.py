import pytest
from travel_agents.graph import get_app, make_checkpointer
from travel_agents.service import decide, plan


@pytest.fixture
def app():
    return get_app(make_checkpointer())


def test_plan_runs_all_agents_and_pauses_before_booking(app, request_goa):
    out = plan(app, "t1", request_goa)
    assert out["status"] == "AWAITING_APPROVAL"
    assert set(out["results"]) == {"preferences", "flights", "hotels", "weather", "itinerary", "budget"}
    assert "Goa" in out["answer"]


def test_approve_books(app, request_goa):
    plan(app, "t2", request_goa)
    out = decide(app, "t2", approved=True)
    assert out["status"] == "BOOKED" and out["booking"]["flight"]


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
