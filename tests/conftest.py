from datetime import date

import pytest

from travel_agents.contracts import TripRequest


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Tests never call Gemini or Postgres."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)


@pytest.fixture
def request_goa():
    return TripRequest(origin="Hyderabad", destination="Goa", start_date=date(2027, 1, 10),
                       end_date=date(2027, 1, 12), travelers=2, budget_inr=40000,
                       raw_message="relaxed veg trip, love beaches and food")
