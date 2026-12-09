"""One module per agent. Each exposes ``run(state: TripState) -> AgentResult``.

Keep the signature and the output model from ``travel_agents/contracts.py``
the same when you change an agent.
"""
from . import budget, flights, hotels, itinerary, preferences, transport, weather

REGISTRY = {
    "preferences": preferences.run,
    "flights": flights.run,
    "transport": transport.run,
    "hotels": hotels.run,
    "weather": weather.run,
    "itinerary": itinerary.run,
    "budget": budget.run,
}
