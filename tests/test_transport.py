"""Transport agent: trains and buses next to flights, and picking the best mode."""
from datetime import date

import pytest

from travel_agents.agents import budget, flights, preferences, transport
from travel_agents.contracts import Preferences, TransportOption, TripRequest, TripState

TODAY = date(2026, 12, 1)


def trip(origin="Hyderabad", dest="Goa", days=3, travelers=1, budget_inr=None, **prefs) -> TripState:
    req = TripRequest(origin=origin, destination=dest, start_date=date(2027, 1, 10),
                      end_date=date(2027, 1, 9 + days), travelers=travelers, budget_inr=budget_inr)
    s = TripState(request=req, preferences=Preferences(**prefs))
    s.results["flights"] = flights.run(s)
    return s


def picked(s: TripState) -> TransportOption:
    return transport.run(s).data[0]


# ---- search ----
def test_results_are_stable_and_cover_every_mode():
    a, b = transport.run(trip()), transport.run(trip())
    assert a.data == b.data and a.is_mock
    assert {o.mode for o in a.data} == {"flight", "train", "bus"}
    assert len(a.data) <= 3 * transport.MAX_PER_MODE


def test_train_fares_follow_indian_railways_classes():
    fare = {}
    for cls, want in (("budget", "SL"), ("mid", "3A"), ("luxury", "2A")):
        trains = [t for t in transport.search_trains("Hyderabad", "Delhi", date(2027, 1, 10), cls, today=TODAY)
                  if t.service_name.endswith(("Express", "Superfast Express")) and "Rajdhani" not in t.service_name
                  and "Duronto" not in t.service_name]
        assert trains and all(t.travel_class.startswith(want) for t in trains)
        fare[want] = min(t.price_inr for t in trains)
    # Hyderabad-Delhi is about 1,650 rail km: SL ~Rs 700, 3A ~Rs 1,900, 2A ~Rs 2,700 on a normal express.
    assert 500 < fare["SL"] < 1000 < fare["3A"] < 2600 < fare["2A"] < 3800


def test_trains_and_buses_are_realistic():
    for o in transport.search_trains("Hyderabad", "Goa", date(2027, 1, 10), today=TODAY):
        assert o.operator == "Indian Railways" and len(o.service_no) == 5 and o.service_no.isdigit()
        assert 6 * 60 < o.duration_min < 18 * 60 and 300 < o.price_inr < 3000
    for o in transport.search_buses("Hyderabad", "Goa", date(2027, 1, 10)):
        assert 10 * 60 < o.duration_min < 20 * 60 and 500 < o.price_inr < 3000
        assert o.door_to_door_min > o.duration_min


def test_overnight_services_arrive_on_day_one():
    day = date(2027, 1, 10)
    for o in transport.search_trains("Delhi", "Kochi", day, today=TODAY) + transport.search_buses("Hyderabad", "Goa", day):
        assert o.arrive[:10] == day.isoformat() and o.depart < o.arrive


def test_no_bus_on_very_long_routes():
    assert transport.search_buses("Delhi", "Kochi", date(2027, 1, 10)) == []
    assert transport.search_buses("Delhi", "Jaipur", date(2027, 1, 10))


def test_rajdhani_only_runs_to_delhi():
    for o in transport.search_trains("Mumbai", "Chennai", date(2027, 1, 10), today=TODAY):
        assert "Rajdhani" not in o.service_name


def test_train_booking_window_is_60_days():
    far = transport.search_trains("Hyderabad", "Goa", date(2027, 6, 10), today=TODAY)
    assert all(o.availability.startswith("Booking opens") for o in far)
    near = transport.search_trains("Hyderabad", "Goa", date(2027, 1, 10), today=TODAY)
    assert all(o.availability.split()[0] in ("AVAILABLE", "RAC", "WL") for o in near)


# ---- comparing and picking ----
def test_waitlisted_train_ranks_below_a_confirmed_one():
    base = transport.search_trains("Hyderabad", "Goa", date(2027, 1, 10), today=TODAY)[0]
    ok = base.model_copy(update={"availability": "AVAILABLE 40"})
    wl = base.model_copy(update={"availability": "WL 30"})
    assert transport.score(ok, 2.5) < transport.score(wl, 2.5)


def test_budget_traveller_on_a_tight_budget_takes_the_train_or_bus():
    s = trip(travelers=2, budget_inr=15000, hotel_class="budget")
    best = picked(s)
    assert best.mode in ("train", "bus") and "Saves money on a tight budget" in best.highlights


def test_luxury_traveller_on_a_long_route_flies():
    assert picked(trip("Delhi", "Kochi", hotel_class="luxury")).mode == "flight"


def test_short_trip_far_away_flies_even_mid_range():
    # 40 hours on a train would eat most of a 5-day trip.
    assert picked(trip("Delhi", "Kochi", days=5)).mode == "flight"


@pytest.mark.parametrize("mode", ["flight", "train", "bus"])
def test_user_chosen_mode_comes_first(mode):
    r = transport.run(trip(travel_mode=mode))
    assert r.data[0].mode == mode and f"You asked to travel by {mode}" in r.data[0].highlights
    assert {o.mode for o in r.data} == {"flight", "train", "bus"}  # others kept for comparison


def test_impossible_mode_falls_back_with_a_note():
    r = transport.run(trip("Delhi", "Kochi", travel_mode="bus"))
    assert r.status == "partial" and "too long for a direct bus" in r.errors[0]
    assert r.data and r.data[0].mode != "bus"


def test_highlights_mark_cheapest_and_fastest():
    opts = transport.run(trip()).data
    cheapest = min(opts, key=lambda o: o.price_inr)
    fastest = min(opts, key=lambda o: o.door_to_door_min)
    assert "Recommended" in opts[0].highlights
    assert "Cheapest" in cheapest.highlights and "Fastest door to door" in fastest.highlights


def test_works_without_flight_results():
    s = trip()
    s.results.pop("flights")
    r = transport.run(s)
    assert r.status == "partial" and {o.mode for o in r.data} == {"train", "bus"}


# ---- other agents use the pick ----
def test_budget_counts_the_chosen_mode_and_suggests_cheaper_ones():
    s = trip(travelers=2, budget_inr=3000, travel_mode="flight")
    s.results["transport"] = transport.run(s)
    b = budget.run(s).data
    chosen = s.data("transport")[0]
    assert b.transport_mode == "flight" and b.flight_inr == chosen.price_inr * 2 * 2
    assert any(("the train" in t or "bus" in t) and "saves Rs" in t for t in b.suggestions)


def test_budget_falls_back_to_flights_when_transport_missing():
    s = trip(travelers=2)
    b = budget.run(s).data
    assert b.transport_mode == "flight" and b.flight_inr == s.data("flights")[0].price_inr * 4


@pytest.mark.parametrize("text, mode", [
    ("Goa by train with family", "train"),
    ("we want to take a bus, overnight sleeper bus is fine", "bus"),
    ("non-stop flights only", "flight"),
    ("relaxed veg trip, love beaches", "any"),
    ("I am training for a marathon", "any"),
])
def test_preferences_detect_travel_mode(text, mode):
    assert preferences.parse_keywords(text).travel_mode == mode


def test_preferences_clean_unknown_mode(monkeypatch, request_goa):
    monkeypatch.setattr("travel_agents.llm.generate_json", lambda *a, **k: Preferences(travel_mode="Rocket"))
    assert preferences.run(TripState(request=request_goa)).data.travel_mode == "any"
