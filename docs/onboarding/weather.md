# Weather & Local Info: guide for Bhavya (issue #6)

**File:** `travel_agents/agents/weather.py` · **Run your tests:** `pytest -q -k weather`

## What it does today
1. If the trip starts within 15 days, calls the **Open-Meteo** forecast API (free, no key) with
   an 8 s timeout and creates warnings for days with 60%+ rain chance or 36°C+.
2. For later trips, or if the API fails, uses each city's rainy and hot months from the
   knowledge base and marks the result `partial`.
3. Adds visa (domestic: photo ID), safety and food tips for the city.

## Where it fits
Runs in parallel with flights and hotels. **Itinerary** reads the rainy days (alerts with
`day` set and `severity="warning"`) to put indoor places on those days.

## Improvements you can own
1. **Geocoding for any city.** Use Open-Meteo's free geocoding API so weather works for
   cities not in the knowledge base. Mock the HTTP call in tests.
2. **International trips.** Add a small visa table (e.g. Thailand, Dubai, Singapore for Indian
   passports) and a currency note.
3. **Packing list.** Turn the alerts into a short packing list (umbrella, sunscreen, warm
   layers) as an extra alert kind.

## Questions to be ready for in review
- What does the agent return if the internet is down?
