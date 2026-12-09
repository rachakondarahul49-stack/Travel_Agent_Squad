"""Every agent must follow the shared contract. Owners: add your own tests too."""
import pytest

from travel_agents.agents import REGISTRY, budget, flights, hotels, itinerary, preferences
from travel_agents.contracts import AgentResult, TripState


@pytest.mark.parametrize("name", list(REGISTRY))
def test_agent_returns_result_with_its_name(name, request_goa):
    result = REGISTRY[name](TripState(request=request_goa))
    assert isinstance(result, AgentResult)
    assert result.agent == name


def test_preferences_parse_message(request_goa):
    p = preferences.run(TripState(request=request_goa)).data
    assert p.food == "veg" and p.pace == "relaxed" and "beach" in p.interests


def test_flights_sorted_cheapest_first(request_goa):
    prices = [f.price_inr for f in flights.run(TripState(request=request_goa)).data]
    assert prices == sorted(prices)


def test_itinerary_one_plan_per_day(request_goa):
    days = itinerary.run(TripState(request=request_goa)).data
    assert len(days) == 3


def _full_state(req):
    s = TripState(request=req)
    for mod in (flights, hotels, itinerary):
        s.results[mod.NAME] = mod.run(s)
    return s


def test_budget_over_and_within(request_goa):
    s = _full_state(request_goa)
    report = budget.run(s).data
    assert report.total_inr == report.flight_inr + report.hotel_inr + report.activities_inr
    assert report.status == ("OVER_BUDGET" if report.total_inr > 40000 else "WITHIN_BUDGET")

    s.request = request_goa.model_copy(update={"budget_inr": 10_000_000})
    assert budget.run(s).data.status == "WITHIN_BUDGET"


def test_budget_partial_when_inputs_missing(request_goa):
    r = budget.run(TripState(request=request_goa))
    assert r.status == "partial" and r.errors
