"""The Gradio dashboard renderers: pure functions, so no browser needed."""
from datetime import date

import pytest

pytest.importorskip("gradio")
from travel_agents.contracts import TripRequest  # noqa: E402
from travel_agents.graph import get_app  # noqa: E402
from travel_agents.service import decide, plan  # noqa: E402
from travel_agents.ui import build_demo, chat_reply, render_booking, render_empty, render_plan, render_status  # noqa: E402


@pytest.fixture(scope="module")
def planned():
    app = get_app()
    req = TripRequest(origin="Hyderabad", destination="Goa", start_date=date(2027, 1, 10),
                      end_date=date(2027, 1, 12), travelers=2, budget_inr=40000, raw_message="relaxed veg beaches")
    return app, plan(app, "ui-1", req), req.model_dump(mode="json")


def test_plan_dashboard_has_every_section(planned):
    _, out, req = planned
    html = render_plan(out, req)
    for part in ("Hyderabad", "Goa", "Flight", "Hotel", "Day 1", "Day 3", "Weather &amp; local info",
                 "Cost breakdown", "Estimated total"):
        assert part in html, part


def test_chat_reply_is_short_and_asks_for_approval(planned):
    _, out, req = planned
    msg = chat_reply(out, req)
    assert "Hyderabad → Goa" in msg and "Approve & book" in msg and len(msg) < 400


def test_booking_card(planned):
    app, _, _ = planned
    assert "TAS-" in render_booking(decide(app, "ui-1", True))
    assert "cancelled" in render_booking({"status": "REJECTED"})


def test_user_text_is_escaped():
    out = {"results": {"hotels": {"status": "ok", "data": [
        {"name": "<script>alert(1)</script>", "area": "x", "rating": 4, "price_per_night_inr": 100}]}}}
    html = render_plan(out)
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_status_and_empty_states():
    assert "Awaiting your approval" in render_status("AWAITING_APPROVAL")
    assert "You approve" in render_empty()


def test_demo_builds():
    assert build_demo(get_app()) is not None
