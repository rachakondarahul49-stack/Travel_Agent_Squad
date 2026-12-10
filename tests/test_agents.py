"""Every agent must follow the shared contract, plus per-agent behaviour."""
from datetime import date, timedelta

import pytest

from travel_agents.agents import REGISTRY, budget, flights, hotels, itinerary, preferences, transport, weather
from travel_agents.contracts import AgentResult, Alert, Preferences, TripState
from travel_agents.contracts import OUTPUT_TYPES
from pydantic import TypeAdapter


def run_all(req, prefs=None):
    s = TripState(request=req, preferences=prefs or preferences.run(TripState(request=req)).data)
    for mod in (flights, transport, hotels, weather, itinerary, budget):
        s.results[mod.NAME] = mod.run(s)
    return s


@pytest.mark.parametrize("name", list(REGISTRY))
def test_agent_follows_contract(name, request_goa):
    s = run_all(request_goa)
    result = REGISTRY[name](s)
    assert isinstance(result, AgentResult) and result.agent == name
    TypeAdapter(OUTPUT_TYPES[name]).validate_python(result.data)


@pytest.mark.parametrize("name", ["flights", "transport", "hotels", "weather", "itinerary"])
def test_unknown_city_is_an_error_not_a_crash(name, request_goa):
    req = request_goa.model_copy(update={"destination": "Atlantis"})
    r = REGISTRY[name](TripState(request=req))
    assert r.status == "error" and r.errors


# ---- preferences ----
def test_preferences_keywords():
    p = preferences.parse_keywords("Relaxed veg trip, love beaches and food, no trekking, direct flights only, budget 40k")
    assert p.food == "veg" and p.pace == "relaxed" and p.hotel_class == "mid"
    assert {"beach", "food"} <= set(p.interests) and "trek" in p.avoid and p.nonstop_only


def test_preferences_luxury_and_nonveg():
    p = preferences.parse_keywords("luxury non-veg food tour with nightlife")
    assert p.hotel_class == "luxury" and p.food == "non-veg" and "nightlife" in p.interests


def test_preferences_uses_gemini_when_available(request_goa, monkeypatch):
    fake = Preferences(food="jain", interests=["history", "made-up-tag"], hotel_class="weird")
    monkeypatch.setattr("travel_agents.llm.generate_json", lambda *a, **k: fake)
    p = preferences.run(TripState(request=request_goa)).data
    assert p.food == "jain" and p.interests == ["history"] and p.hotel_class == "mid"


def test_preferences_sends_few_shot_examples(request_goa, monkeypatch):
    def generate_json(prompt, schema, *, system):
        assert prompt == f"User message: {request_goa.raw_message.strip()}"
        assert schema is Preferences
        outputs = [line.removeprefix("Preferences: ") for line in system.splitlines()
                   if line.startswith("Preferences: ")]
        assert [schema.model_validate_json(output) for output in outputs] == [
            Preferences(),
            Preferences(food="jain", hotel_class="luxury", pace="relaxed"),
            Preferences(travel_mode="train", interests=["history"], avoid=["trek"]),
            Preferences(hotel_class="budget", pace="packed", interests=["culture"],
                        nonstop_only=True, travel_mode="flight"),
        ]
        return Preferences()

    monkeypatch.setattr("travel_agents.llm.generate_json", generate_json)
    assert preferences.run(TripState(request=request_goa)).data == Preferences()


# ---- flights ----
def test_flights_stable_ranked_and_realistic(request_goa):
    a = flights.run(TripState(request=request_goa)).data
    b = flights.run(TripState(request=request_goa)).data
    assert a == b and 1 <= len(a) <= 5
    for f in a:
        assert 2000 < f.price_inr < 20000 and f.duration_min > 45 and f.arrive > f.depart


def test_flights_nonstop_only(request_goa):
    s = TripState(request=request_goa, preferences=Preferences(nonstop_only=True))
    assert all(f.stops == 0 for f in flights.run(s).data)


def test_longer_route_costs_more(request_goa):
    near = flights.search_schedule("Hyderabad", "Bengaluru", date(2027, 1, 10), today=date(2026, 12, 1))
    far = flights.search_schedule("Hyderabad", "Delhi", date(2027, 1, 10), today=date(2026, 12, 1))
    avg = lambda xs: sum(x.price_inr for x in xs) / len(xs)
    assert avg(far) > avg(near)


# ---- hotels ----
def test_hotels_match_class(request_goa):
    for cls in ("budget", "mid", "luxury"):
        s = TripState(request=request_goa.model_copy(update={"budget_inr": None}), preferences=Preferences(hotel_class=cls))
        top = hotels.run(s).data[0]
        assert any(top.name.startswith(b) for b in hotels.HOTEL_BRANDS[cls])


def test_hotels_respect_budget_cap(request_goa):
    s = TripState(request=request_goa.model_copy(update={"budget_inr": 8000}), preferences=Preferences(hotel_class="luxury"))
    assert hotels.run(s).data[0].price_per_night_inr <= 8000 * 0.45 / 2


# ---- weather ----
def test_weather_climate_rainy_season(request_goa):
    req = request_goa.model_copy(update={"start_date": date(2027, 7, 10), "end_date": date(2027, 7, 11)})
    alerts = weather.run(TripState(request=req)).data
    assert sum(a.severity == "warning" and a.day is not None for a in alerts) == 2
    assert {a.kind for a in alerts} >= {"visa", "safety", "food"}


def test_weather_uses_live_forecast(request_goa, monkeypatch):
    start = date.today() + timedelta(days=2)
    req = request_goa.model_copy(update={"start_date": start, "end_date": start + timedelta(days=1)})
    fake = {"daily": {"time": [start.isoformat(), (start + timedelta(days=1)).isoformat()],
                      "temperature_2m_max": [31, 37], "temperature_2m_min": [22, 25],
                      "precipitation_probability_max": [80, 10]}}
    monkeypatch.setattr("travel_agents.agents.weather.http_get_json", lambda *a, **k: fake)
    r = weather.run(TripState(request=req))
    warnings = [a for a in r.data if a.severity == "warning"]
    assert r.status == "ok" and not r.is_mock and len(warnings) == 2


def test_weather_falls_back_when_api_down(request_goa):
    start = date.today() + timedelta(days=1)
    req = request_goa.model_copy(update={"start_date": start, "end_date": start + timedelta(days=1)})
    r = weather.run(TripState(request=req))
    assert r.status == "partial" and r.data


# ---- itinerary ----
def test_itinerary_uses_only_knowledge_base(request_goa):
    from travel_agents.rag import _DOCS
    days = itinerary.run(TripState(request=request_goa, preferences=Preferences(interests=["beach"]))).data
    assert len(days) == 3
    assert all(src in _DOCS and _DOCS[src].city == "Goa" for d in days for src in d.sources)
    assert len({s for d in days for s in d.sources}) == sum(len(d.sources) for d in days)  # no repeats


def test_itinerary_respects_pace_and_avoid(request_goa):
    from travel_agents.rag import _DOCS
    prefs = Preferences(pace="packed", avoid=["trek"])
    days = itinerary.run(TripState(request=request_goa, preferences=prefs)).data
    hours = [sum(_DOCS[s].hours for s in d.sources) for d in days]
    assert max(hours) <= 10
    assert not any("trek" in _DOCS[s].tags for d in days for s in d.sources)


def test_itinerary_puts_indoor_sights_on_rainy_day(request_goa):
    from travel_agents.rag import _DOCS
    req = request_goa.model_copy(update={"start_date": date(2027, 1, 10), "end_date": date(2027, 1, 12)})
    s = TripState(request=req, preferences=Preferences(interests=["beach", "history"]))
    s.results["weather"] = AgentResult(agent="weather", data=[Alert(kind="weather", severity="warning", day=date(2027, 1, 11), message="rain")])
    day2 = itinerary.run(s).data[1]
    assert day2.sources and not itinerary._is_outdoor(_DOCS[day2.sources[0]])


def test_itinerary_ignores_ids_gemini_invents(request_goa, monkeypatch):
    picks = [itinerary._DayPick(day=1, doc_ids=["goa-1", "fake-99"]), itinerary._DayPick(day=2, doc_ids=["goa-1", "goa-2"])]
    monkeypatch.setattr("travel_agents.llm.generate_json", lambda *a, **k: picks)
    days = itinerary.run(TripState(request=request_goa)).data
    assert days[0].sources == ["goa-1"] and days[1].sources == ["goa-2"]


# ---- budget ----
def test_budget_adds_up(request_goa):
    b = run_all(request_goa).data("budget")
    assert b.total_inr == pytest.approx(b.flight_inr + b.hotel_inr + b.activities_inr + b.food_transport_inr)


def test_budget_over_gives_concrete_savings(request_goa):
    req = request_goa.model_copy(update={"budget_inr": 5000})
    b = run_all(req, Preferences(hotel_class="luxury")).data("budget")
    assert b.status == "OVER_BUDGET" and b.difference_inr == pytest.approx(b.total_inr - 5000)
    assert b.suggestions and any("saves Rs" in t for t in b.suggestions)


def test_budget_partial_when_inputs_missing(request_goa):
    r = budget.run(TripState(request=request_goa))
    assert r.status == "partial" and r.errors
