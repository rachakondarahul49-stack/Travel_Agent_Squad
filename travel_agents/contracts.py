"""Shared contract for every agent in the squad.

Every agent is a function with the same signature:

    def run(state: TripState) -> AgentResult

* It READS what it needs from ``state`` (the request, preferences, and the
  results of agents that ran before it).
* It RETURNS an ``AgentResult`` whose ``data`` matches that agent's output model
  below. The orchestrator stores it in ``state.results[<agent name>]``.
* It never modifies ``state`` directly and never calls another agent.

Change this file only through a PR reviewed by the TL, because every agent
depends on it.
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, TypeAdapter, model_validator


# --------------------------------------------------------------------------
# Input
# --------------------------------------------------------------------------
class TripRequest(BaseModel):
    """What the user asked for, after the chat message has been parsed."""

    origin: str = Field(examples=["Hyderabad"])
    destination: str = Field(examples=["Goa"])
    start_date: date
    end_date: date
    travelers: int = Field(default=1, ge=1)
    budget_inr: float | None = Field(default=None, gt=0, description="Total trip budget in INR")
    raw_message: str = Field(default="", description="The user's original message")

    @model_validator(mode="after")
    def _dates_in_order(self) -> "TripRequest":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self

    @property
    def nights(self) -> int:
        return max((self.end_date - self.start_date).days, 1)


# --------------------------------------------------------------------------
# Per-agent outputs (the shape of AgentResult.data)
# --------------------------------------------------------------------------
class Preferences(BaseModel):  # agent: preferences (Jayasree)
    # No `examples=` here: Gemini's response_schema does not accept them.
    food: str | None = Field(default=None, description="veg, non-veg, jain, or null")
    hotel_class: str = Field(default="mid", description="budget, mid or luxury")
    pace: str = Field(default="moderate", description="relaxed, moderate or packed")
    interests: list[str] = Field(default_factory=list, description="interest tags, e.g. beach, food")
    nonstop_only: bool = False
    travel_mode: str = Field(default="any", description="any, flight, train or bus")
    avoid: list[str] = Field(default_factory=list, description="interest tags to skip")
    hotel_amenities: list[str] = Field(
    default_factory=list,
    description="Requested hotel amenities, e.g. pool, breakfast, wifi, parking"
)


class FlightOption(BaseModel):  # agent: flights (Sathwika)
    airline: str
    flight_no: str
    depart: str
    arrive: str
    price_inr: float
    stops: int = 0
    duration_min: int = 0


class TransportOption(BaseModel):  # agent: transport (TL, Architecture & Integration)
    """One way to reach the destination: a flight, a train or a bus, in one class."""

    mode: str = Field(description="flight, train or bus")
    operator: str = Field(description="Airline, 'Indian Railways' or the bus operator")
    service_no: str = Field(description="Flight number, 5-digit train number or bus service code")
    service_name: str = Field(default="", description="e.g. train name or bus type")
    travel_class: str = Field(default="", description="e.g. Economy, 3A, SL, CC, AC Sleeper")
    depart: str
    arrive: str
    duration_min: int
    door_to_door_min: int = Field(description="duration plus getting to the airport/station and check-in")
    price_inr: float = Field(description="Fare per person, one way")
    stops: int = 0
    overnight: bool = False
    availability: str = Field(default="AVAILABLE", description="AVAILABLE n, RAC n or WL n (trains)")
    highlights: list[str] = Field(default_factory=list, description="Why it is listed, e.g. Cheapest")


class HotelOption(BaseModel):  # agent: hotels (Sumegha Reddy)
    name: str
    area: str
    rating: float = Field(ge=0, le=5)
    price_per_night_inr: float
    amenities: list[str] = Field(
    default_factory=list,
    description="Amenities available at the hotel"
)


class DayPlan(BaseModel):  # agent: itinerary (Sanjana)
    day: int
    date: date
    activities: list[str]
    est_cost_inr: float = 0
    sources: list[str] = Field(default_factory=list, description="RAG source ids/titles")


class Alert(BaseModel):  # agent: weather (Bhavya)
    kind: str = Field(examples=["weather", "visa", "safety", "food"])
    message: str
    day: date | None = Field(default=None, description="Set when the alert is about one specific date")
    severity: str = Field(default="info", examples=["info", "warning"])


class BudgetReport(BaseModel):  # agent: budget (Sriharsha)
    flight_inr: float = Field(description="Round-trip travel to the destination for the group, whichever mode was picked (see transport_mode)")
    hotel_inr: float
    activities_inr: float
    food_transport_inr: float = 0
    total_inr: float
    budget_inr: float | None
    status: str = Field(examples=["WITHIN_BUDGET", "OVER_BUDGET", "NO_BUDGET"])
    transport_mode: str = Field(default="flight", description="Mode counted in flight_inr: flight, train or bus")
    difference_inr: float = 0
    suggestions: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Envelope every agent returns
# --------------------------------------------------------------------------
class Status(str, Enum):
    OK = "ok"
    PARTIAL = "partial"  # some data, but something was missing or mocked
    ERROR = "error"


class AgentResult(BaseModel):
    agent: str
    status: Status = Status.OK
    data: Any = None
    errors: list[str] = Field(default_factory=list)
    is_mock: bool = Field(default=False, description="True while the agent returns fake data")


# --------------------------------------------------------------------------
# State passed through the graph
# --------------------------------------------------------------------------
class TripState(BaseModel):
    request: TripRequest
    preferences: Preferences = Field(default_factory=Preferences)
    results: dict[str, AgentResult] = Field(default_factory=dict)
    final_answer: str = ""

    def data(self, agent: str) -> Any:
        """Typed data from an agent that already ran, or None.

        Checkpointing can turn models into plain dicts, so the data is
        re-validated into the agent's output type every time.
        """
        r = self.results.get(agent)
        if not r or r.status == Status.ERROR or r.data is None:
            return None
        adapter = _ADAPTERS.get(agent)
        return adapter.validate_python(r.data) if adapter else r.data


# What each agent puts in AgentResult.data
OUTPUT_TYPES: dict[str, Any] = {
    "preferences": Preferences,
    "flights": list[FlightOption],
    "transport": list[TransportOption],
    "hotels": list[HotelOption],
    "weather": list[Alert],
    "itinerary": list[DayPlan],
    "budget": BudgetReport,
}
_ADAPTERS = {name: TypeAdapter(t) for name, t in OUTPUT_TYPES.items()}
AGENT_NAMES = tuple(OUTPUT_TYPES)
