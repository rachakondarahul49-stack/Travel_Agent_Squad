# User Preference Agent: guide for Jayasree (issue #5)

**File:** `travel_agents/agents/preferences.py` · **Run your tests:** `pytest -q -k preferences`

## What it does today
1. Sends the user's message to Gemini with **structured output**: the response must match the
   `Preferences` schema (food, hotel_class, pace, interests, avoid, nonstop_only).
2. Without a key, or if Gemini fails, `parse_keywords()` reads the same fields with keyword
   rules (for example "no trekking" goes to `avoid`).
3. `_clean()` drops unknown tags and fixes invalid values either way.

## Where it fits
Runs first. Hotels use `hotel_class` and `interests`; flights use `nonstop_only`; the transport agent uses
`travel_mode` ("by train" -> train first) and `hotel_class` (train class, bus type); itinerary
uses `pace`, `interests` and `avoid`; budget uses `hotel_class` for food costs.

## Improvements you can own
1. **Memory across trips** (issue says "past choices"). Save each user's preferences (keyed by a
   user id) and pre-fill them next time. Start with a JSON file, then the Supabase database.
2. **Few-shot prompting** (sir's Aug 12 session). Add 3-4 example messages with expected output
   to `SYSTEM` and measure the difference with an eval set of 15 messages.
3. **More signals.** Kids, elderly parents, accessibility needs, dietary restrictions beyond veg.

## Questions to be ready for in review
- Why does the agent validate Gemini's answer again in `_clean()`?
