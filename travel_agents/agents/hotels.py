"""Hotel Search & Booking Agent. Owner: Sumegha Reddy (issue #2).

Job: find hotels in the destination that match the user's class, interests and
budget, and rank them.

Reads: state.request (destination, nights, travelers, budget_inr), state.preferences
Returns: AgentResult(data=list[HotelOption]), best match first

How: like flights, live hotel APIs need paid keys, so the agent searches a
simulated inventory (real brands and neighbourhoods per city, stable prices).
Ranking scores rating, price for the chosen class, and whether the area suits
the user's interests (for example, beach areas for beach lovers).
"""
from __future__ import annotations

from travel_agents.contracts import AgentResult, HotelOption, Status, TripState
from travel_agents.data.destinations import CITIES, HOTEL_BASE_PRICE, HOTEL_BRANDS, find_city
from travel_agents.util import seeded_rng

NAME = "hotels"

AREA_TAGS = {
    "beach": ["beach", "calangute", "anjuna", "colva", "juhu", "besant", "fort kochi"],
    "history": ["old city", "charminar", "fort", "amer", "dashashwamedh", "mylapore", "colaba"],
    "shopping": ["mi road", "connaught", "t nagar", "bandra", "karol bagh"],
    "nightlife": ["anjuna", "calangute", "indiranagar", "koramangala", "bandra"],
    "views": ["lake pichola", "fateh sagar", "marine drive", "assi ghat"],
}


def search_inventory(city: str, hotel_class: str) -> list[HotelOption]:
    info = CITIES[city]
    out = []
    for cls in ("budget", "mid", "luxury"):
        rng = seeded_rng("hotels", city, cls)
        for brand in HOTEL_BRANDS[cls]:
            area = rng.choice(info["areas"])
            out.append(HotelOption(
                name=f"{brand} {area}",
                area=area,
                rating=round(rng.uniform(3.4, 4.3) + (0.4 if cls == "luxury" else 0.1 if cls == "mid" else 0), 1),
                price_per_night_inr=round(HOTEL_BASE_PRICE[cls] * rng.uniform(0.8, 1.35) / 50) * 50,
            ))
    return out


def area_bonus(area: str, interests: list[str]) -> float:
    a = area.lower()
    return sum(0.3 for i in interests if any(t in a for t in AREA_TAGS.get(i, [])))


def rank(hotels: list[HotelOption], hotel_class: str, interests: list[str], max_per_night: float | None) -> list[HotelOption]:
    target = HOTEL_BASE_PRICE.get(hotel_class, HOTEL_BASE_PRICE["mid"])
    pool = [h for h in hotels if max_per_night is None or h.price_per_night_inr <= max_per_night] or hotels

    def score(h: HotelOption) -> float:
        price_fit = -abs(h.price_per_night_inr - target) / target  # 0 is a perfect fit for the class
        return h.rating + 1.5 * price_fit + area_bonus(h.area, interests)

    return sorted(pool, key=score, reverse=True)[:5]


def run(state: TripState) -> AgentResult:
    req, prefs = state.request, state.preferences
    city = find_city(req.destination)
    if city is None:
        return AgentResult(agent=NAME, status=Status.ERROR,
                           errors=[f"No hotel data for {req.destination}. Supported: {', '.join(CITIES)}"])
    rooms = (req.travelers + 1) // 2
    # Spend at most ~45% of the trip budget on rooms.
    cap = req.budget_inr * 0.45 / (req.nights * rooms) if req.budget_inr else None
    ranked = rank(search_inventory(city, prefs.hotel_class), prefs.hotel_class, prefs.interests, cap)
    return AgentResult(agent=NAME, data=ranked, is_mock=True)
