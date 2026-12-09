"""Hotel Search & Booking Agent. Owner: Sumegha Reddy (issue #2).

Reads: state.request (destination, dates), state.preferences.hotel_class
Returns: AgentResult(data=list[HotelOption]) best match first
"""
from travel_agents.contracts import AgentResult, HotelOption, TripState

NAME = "hotels"

# MOCK: replace with Places/Booking API or a mock dataset file.
_PRICE_BY_CLASS = {"budget": 1800, "mid": 4000, "luxury": 11000}


def run(state: TripState) -> AgentResult:
    base = _PRICE_BY_CLASS.get(state.preferences.hotel_class, 4000)
    city = state.request.destination
    options = [
        HotelOption(name=f"{city} Residency", area="City centre", rating=4.1, price_per_night_inr=base),
        HotelOption(name=f"Sea Breeze {city}", area="Near beach", rating=4.4, price_per_night_inr=base * 1.3),
        HotelOption(name=f"{city} Stay Inn", area="Near station", rating=3.8, price_per_night_inr=base * 0.8),
    ]
    options.sort(key=lambda h: (-h.rating, h.price_per_night_inr))
    return AgentResult(agent=NAME, data=options, is_mock=True)
