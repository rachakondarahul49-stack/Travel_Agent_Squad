from datetime import date

import pytest
from pydantic import ValidationError

from travel_agents.contracts import TripRequest, TripState, AgentResult, Status


def test_end_before_start_rejected():
    with pytest.raises(ValidationError):
        TripRequest(origin="A", destination="B", start_date=date(2027, 1, 5), end_date=date(2027, 1, 1))


def test_nights(request_goa):
    assert request_goa.nights == 2


def test_data_ignores_errored_agents(request_goa):
    s = TripState(request=request_goa, results={"flights": AgentResult(agent="flights", status=Status.ERROR, data=[1])})
    assert s.data("flights") is None
    assert s.data("hotels") is None


def test_data_revalidates_plain_dicts(request_goa):
    raw = {"airline": "X", "flight_no": "X1", "depart": "a", "arrive": "b", "price_inr": 100}
    s = TripState(request=request_goa, results={"flights": AgentResult(agent="flights", data=[raw])})
    assert s.data("flights")[0].flight_no == "X1"


def test_gemini_accepts_our_response_schemas():
    """Gemini's response_schema rejects some JSON-schema keys (e.g. examples)."""
    from google import genai
    from google.genai import _transformers as t

    from travel_agents.agents.itinerary import _DayPick
    from travel_agents.contracts import Preferences
    from travel_agents.parser import ParsedTrip

    client = genai.Client(api_key="test")
    for schema in (Preferences, ParsedTrip, list[_DayPick]):
        t.t_schema(client._api_client, schema)
