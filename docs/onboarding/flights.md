# Flight Search & Booking: guide for Sathwika (issue #1)

**File:** `travel_agents/agents/flights.py` · **Tests:** `tests/test_agents.py` (search for `flights`)
**Run only your tests:** `pytest -q -k flights`

## What it does today
1. Looks up both cities in the knowledge base (`travel_agents/data/destinations.py`).
2. `search_schedule()` builds a **simulated** schedule: distance between the cities (haversine)
   sets the flight time and base fare; the date (weekend, how many days ahead) raises the price.
   The same inputs always give the same flights (`seeded_rng`), so tests are stable.
3. `rank()` scores each flight as price + 3 Rs per minute of travel + a penalty for night
   departures, keeps the top 5, and filters to non-stop if the user asked for it.
4. Returns `list[FlightOption]`, best first, with `is_mock=True`.

## Where it fits
Runs in parallel with hotels and weather, right after preferences. The **transport** agent puts
your flights next to trains and buses and picks the best way to travel; when a flight wins, the
**budget** agent counts it and the **orchestrator** books it after approval. Keep `rank()`
sensible: your top flights are what the train and bus options are compared against.

## Improvements you can own (pick one or more)
1. **Return flights.** Today the budget assumes the return costs the same as the outbound.
   Search `end_date` in the reverse direction and add the return to the result (talk to Rahul
   about how to add it to the contract).
2. **Real API behind the same interface.** Amadeus Self-Service has a free test environment.
   Add `search_amadeus()` used only when `AMADEUS_API_KEY` is set, with an 8 s timeout and
   fallback to `search_schedule()`. Mock the HTTP call in tests.
3. **Time-of-day preference.** Let users say "morning flight": add a preference field and
   boost matching departures in `rank()`. Add a test for it.

## Questions to be ready for in review
- Why is ranking not just "cheapest first"?
- What happens if the API is down or slow?
