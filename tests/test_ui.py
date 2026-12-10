"""The Gradio dashboard renderers: pure functions, so no browser needed."""
import json
from datetime import date

import pytest

pytest.importorskip("gradio")
from travel_agents.contracts import TripRequest  # noqa: E402
from travel_agents.graph import get_app  # noqa: E402
from travel_agents.service import decide, plan  # noqa: E402
from travel_agents.ui import (build_demo, chat_reply, render_booking, render_bookings, render_empty, render_plan,  # noqa: E402
                              render_status)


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


def test_dashboard_compares_travel_modes(planned):
    _, out, req = planned
    html = render_plan(out, req)
    assert "Best by mode" in html and "Door to door" in html and "Other ways to travel" in html
    assert "✓ Pick" in html and "🚆" in html and "🚌" in html


def test_booking_card_shows_train():
    html = render_booking({"status": "BOOKED", "booking": {"reference": "TAS-1", "mode": "train",
                                                           "travel": "12345 Hyderabad–Goa Express, 3A", "hotel": "X"}})
    assert "🚆 Train" in html and "12345 Hyderabad–Goa Express" in html


def test_old_flight_only_results_still_render():
    out = {"results": {"flights": {"status": "ok", "data": [
        {"airline": "IndiGo", "flight_no": "6E-1", "depart": "2027-01-10 08:00", "arrive": "2027-01-10 09:15",
         "price_inr": 4000, "stops": 0, "duration_min": 75}]}}}
    assert "6E-1" in render_plan(out)
    assert "6E-1" in render_booking({"status": "BOOKED", "booking": {"flight": "6E-1"}})


def test_pick_buttons_only_while_awaiting_approval(planned):
    _, out, req = planned
    html = render_plan(out, req)
    others = [o["service_no"] for o in out["results"]["transport"]["data"][1:]]
    assert html.count('class="tas-pick"') >= 2 and f'data-pick="{others[0]}"' in html
    assert "✓ Picked" in html
    assert 'class="tas-pick"' not in render_plan({**out, "status": "COMPLETED"}, req)


def test_pick_button_value_is_sanitised():
    from travel_agents.ui import _pick_button

    html = _pick_button({"service_no": '6E-1"><script>x</script>'})
    assert 'data-pick="6E-1scriptxscript"' in html and "<script>" not in html


def test_chat_text_reads_gradio_message_parts():
    from travel_agents.ui import _text
    assert _text({"role": "user", "content": "hi "}) == "hi"
    assert _text({"role": "assistant", "content": [{"type": "text", "text": "Working"}]}) == "Working"
    assert _text({"role": "assistant", "content": None}) == ""


def test_chat_reply_in_telugu_and_after_a_change(planned):
    _, out, req = planned
    assert "సిద్ధంగా" in chat_reply(out, req, "Telugu") and "ఆమోదించి బుక్ చేయండి" in chat_reply(out, req, "Telugu")
    changed = chat_reply({**out, "changed": True, "changes": ["10 Jan – 12 Jan (3 days)", "veg food"]}, req)
    assert "updated your plan" in changed and "Changed: 10 Jan – 12 Jan (3 days), veg food." in changed


def test_booking_history_panel():
    assert "No bookings yet" in render_bookings([])
    html = render_bookings([{"reference": "TAS-000042", "origin": "Hyderabad", "destination": "Goa", "start_date": "2027-01-10",
                             "end_date": "2027-01-12", "travelers": 2, "mode": "train", "travel": "12345 Goa Exp, 3A",
                             "hotel": "Sea View", "total_inr": 31000, "booked_at": "2026-12-10T10:00:00+00:00"}])
    for part in ("Your bookings (1)", "Hyderabad → Goa", "TAS-000042", "Sun 10 Jan – 12 Jan 2027", "12345 Goa Exp", "Sea View"):
        assert part in html, part


def test_whole_dashboard_in_hindi(planned):
    _, out, req = planned
    html = render_plan(out, req, "Hindi")
    for part in ("तारीखें", "यात्री", "होटल", "दिन 1", "दिन-वार कार्यक्रम", "खर्च का ब्योरा", "अनुमानित कुल"):
        assert part in html, part
    assert "Cost breakdown" not in html and "Day-by-day" not in html
    assert "आपकी मंज़ूरी" in render_status("AWAITING_APPROVAL", "Hindi")
    assert "ఇక్కడ" in render_empty("Telugu") and "సిద్ధం" in render_status("READY", "Telugu")
    assert "TAS-" in render_booking({"status": "BOOKED", "booking": {"reference": "TAS-1"}}, "Telugu")


def test_plan_text_translated_by_gemini(planned, monkeypatch):
    from travel_agents import i18n

    _, out, req = planned
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr("travel_agents.llm.generate_json",
                        lambda prompt, schema, **k: schema(items=["TE:" + t for t in json.loads(prompt.split("\n", 1)[1])]))
    html = render_plan(out, req, "Telugu")
    first = out["results"]["itinerary"]["data"][0]["activities"][0]
    assert ("TE:" + first) in html
    assert i18n.original("TE:" + first) == first
    assert first in render_plan(out, req, "English")
