"""One module per agent. Each exposes ``run(state: TripState) -> AgentResult``.

Owners replace the MOCK sections with real logic. Keep the signature and the
output model from ``travel_agents/contracts.py`` the same.
"""
from . import budget, flights, hotels, itinerary, preferences, weather

REGISTRY = {
    "preferences": preferences.run,
    "flights": flights.run,
    "hotels": hotels.run,
    "weather": weather.run,
    "itinerary": itinerary.run,
    "budget": budget.run,
}
