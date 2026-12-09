# Hotel Search & Booking: guide for Sumegha Reddy (issue #2)

**File:** `travel_agents/agents/hotels.py` · **Run your tests:** `pytest -q -k hotels`

## What it does today
1. `search_inventory()` builds a **simulated** inventory per city: real brands per class
   (budget, mid, luxury, from `HOTEL_BRANDS`) placed in the city's real neighbourhoods, with
   stable ratings and prices.
2. Applies a budget cap: at most about 45% of the trip budget per room-night.
3. `rank()` scores rating + how close the price is to the user's class + a bonus when the area
   suits their interests (`AREA_TAGS`, e.g. beach areas for beach lovers). Top 5, best first.

## Where it fits
Uses the **preferences** agent's `hotel_class` and `interests`. The **budget** agent prices
`hotels[0]` and suggests the cheapest option when over budget. The orchestrator books `hotels[0]`.

## Improvements you can own
1. **Real data source.** Google Places (with a key) or a curated CSV of real hotels per city.
   Keep `search_inventory()` as the fallback; mock the API in tests.
2. **Amenities and filters.** Add amenities (pool, breakfast, wifi) and let preferences ask for
   them ("hotel with pool"). Coordinate the new preference field with Jayasree and Rahul.
3. **Distance to the plan.** Prefer hotels in the area where most itinerary places are. This
   needs the itinerary's results, so discuss the order of agents with Srimannarayana.

## Questions to be ready for in review
- Why cap price at 45% of the budget? Should it depend on hotel class?
