# Travel Tutor eval report (offline)

Generated 2026-12-09T08:51:15+00:00 · mode **offline** · runtime 1.0 s · reproduce with `python -m evals --offline`

> **Offline run: no Gemini key.** Every agent used its rule-based fallback, so this measures the fallbacks the app uses when Gemini is down or out of quota. The Gemini columns, the pgvector retriever and the LLM judge appear only when the suite runs with `GEMINI_API_KEY` (and `DATABASE_URL` for pgvector).

## Headline

| Metric | Value |  |
| --- | --- | --- |
| Trips passing every check | 35.3% | 17 end-to-end trips |
| Individual checks passing | 95.7% | 345 checks |
| Chat parsing, whole case right | 64.3% | 28 messages |
| Preferences, all fields right | 72.0% | 25 messages |
| Retrieval hit@3 | 96.7% | 30 queries, local |
| Itinerary places grounded in KB | 100.0% | no invented places |

## What is simulated or limited

- Flights, trains, buses and hotels are **simulated** (seeded generators built from real distances, brands and fare rules). Transport checks test the ranking logic, not real availability or real prices.
- `transport.pick_bookable_now` depends on the day the suite runs: trains open for booking 60 days ahead, so a trip months away shows 'Booking opens ...' and fails this check until then.
- Weather is live Open-Meteo only for trips within 15 days; every eval trip is further out, so the seasonal fallback is what is tested.
- Budget recomputation uses the same documented rules as the budget agent (Rs 1,200 food per person per day for mid class, Rs 900 local transport per day, round trip = 2 x one-way fare). It catches wiring and arithmetic bugs, not whether those rules are realistic.
- Labels were written by one person (the TL with Claude) and have not been double-annotated. Several cases were chosen *because* they are hard (typos, Hinglish, negation, unsupported cities), so these numbers are not an estimate of the accuracy on typical user traffic.
- Retrieval labels were written against a 66-document knowledge base (10 cities, 6-8 places each). The itinerary agent asks for k=12, which is more than any city has, so in the app retrieval returns every place in the city and ranking only matters for the order Gemini sees them in.

## 1. Chat parsing (message -> trip request)

28 labelled messages: clear requests, aliases (Bombay, Madras), relative dates, missing details, typos, Hinglish, unsupported cities, past and reversed dates. Field accuracy counts only fields the message states.

| Metric | Rules (offline) |
| --- | --- |
| Whole case right | 64.3% |
| Complete requests turned into a plan | 84.2% |
| Incomplete / invalid requests caught | 77.8% |
| Asked for the right missing detail | 66.7% |
| Field accuracy | 89.9% |
| &nbsp;&nbsp;origin | 89.5% (n=19) |
| &nbsp;&nbsp;destination | 100.0% (n=19) |
| &nbsp;&nbsp;start_date | 84.2% (n=19) |
| &nbsp;&nbsp;end_date | 73.3% (n=15) |
| &nbsp;&nbsp;travelers | 88.9% (n=18) |
| &nbsp;&nbsp;budget_inr | 100.0% (n=19) |

**Failures, Rules (offline)** (10):

- `p11` [unsupported_city] "Hyderabad to Shimla on 10 Jan": asked for ['origin'] instead of ['destination']
- `p12` [typo] "hydrabad to goa 10 jan 3 days": not planned; wrong {'origin': None, 'start_date': '2027-01-03', 'end_date': '2027-01-10'}
- `p13` [hinglish] "mujhe Delhi se Jaipur jana hai 12 feb ko, 2 log, 3 din": wrong {'travelers': 1}
- `p17` [implicit_travelers, lakh] "Delhi to Udaipur 3rd March 2027 for 5 days for a family of 4 with kids, budget 2 lakh": wrong {'travelers': 1}
- `p19` [date_range] "Jaipur to Delhi from 10 to 12 January": wrong {'start_date': '2027-01-12', 'end_date': '2027-01-14'}
- `p20` [invalid, past_date] "Hyderabad to Goa on 1 Dec 2026": planned it anyway as Hyderabad -> Goa 2026-12-01..2026-12-03
- `p21` [invalid, reversed_dates] "Goa to Mumbai from 20 Jan to 15 Jan": planned it anyway as Goa -> Mumbai 2027-01-15..2027-01-20
- `p23` [numeric_dates, alias] "Bangalore to Chennai 14/01/2027 to 16/01/2027": not planned; wrong {'start_date': None, 'end_date': None}
- `p24` [date_range, ambiguous_travelers] "Varanasi trip with parents from Hyderabad, Feb 20-23, budget 70000": wrong {'end_date': '2027-02-22'}
- `p26` [abbreviation] "hyd to goa jan 10": not planned; wrong {'origin': None}

## 2. Preference extraction

25 labelled messages, including negation ("no non-veg", "not a fan of shopping") and traps ("allergic to seafood" is not a beach interest).

| Metric | Keywords (offline) |
| --- | --- |
| All fields right | 72.0% |
| Negation cases all right | 50.0% |
| food accuracy | 96.0% |
| hotel_class accuracy | 100.0% |
| pace accuracy | 100.0% |
| travel_mode accuracy | 100.0% |
| nonstop_only accuracy | 100.0% |
| interests P / R / F1 | 83.3 / 96.2 / 89.3 |
| avoid P / R / F1 | 100.0 / 40.0 / 57.1 |

**Failures, Keywords (offline)** (7):

- `f04` "Jain food please, travelling with elderly parents, temples and spiritual places": interests: got ['food', 'temple'], want ['temple']
- `f10` "I don't like crowded beaches, prefer museums and art": interests: got ['beach', 'culture'], want ['culture']; avoid: got [], want ['beach']
- `f11` "Not a fan of shopping. Want hiking and scenic views": interests: got ['shopping', 'trek', 'views'], want ['trek', 'views']; avoid: got [], want ['shopping']
- `f14` "Vegan please, chill trip, yoga and Ganga aarti": interests: got [], want ['temple']
- `f17` "I'm allergic to seafood": interests: got ['beach'], want []
- `f19` "Not interested in history, want beaches and nightlife": interests: got ['beach', 'history', 'nightlife'], want ['beach', 'nightlife']; avoid: got [], want ['history']
- `f22` "budget trip, no non-veg": food: got non-veg, want veg

## 3. RAG retrieval (itinerary knowledge base)

30 natural-language questions with hand-labelled relevant places ("houseboat on the backwaters" -> Alleppey Backwater Day Cruise). The agent's own queries are interest tags ("beach food things to do in Goa"); those are listed separately because the keyword retriever scores tags directly, so that column is close to circular.

| Metric | Local keyword, natural queries | Local keyword, agent's tag queries |
| --- | --- | --- |
| Queries | 30 | 66 |
| hit@1 | 86.7% | 100.0% |
| hit@3 | 96.7% | 100.0% |
| recall@3 | 95.0% | 98.6% |
| precision@3 | 35.6% | 54.0% |
| MRR | 0.919 | 1.0 |

**Missed at rank 1, Local keyword, natural queries** (4):

- `r05` Jaipur: "astronomy and old scientific instruments" -> got ['jaipur-0', 'jaipur-2', 'jaipur-3'], want ['jaipur-3'] (first relevant at rank 3)
- `r11` Delhi: "morning walk in a green park" -> got ['delhi-1', 'delhi-6', 'delhi-0'], want ['delhi-6'] (first relevant at rank 2)
- `r20` Kochi: "houseboat on the backwaters" -> got ['kochi-0', 'kochi-3', 'kochi-4'], want ['kochi-3'] (first relevant at rank 2)
- `r24` Varanasi: "Buddhist pilgrimage site" -> got ['varanasi-0', 'varanasi-1', 'varanasi-2'], want ['varanasi-3'] (first relevant at rank 4)

## 4. End-to-end trips

17 chat requests run through the whole LangGraph flow (parse -> 7 agents -> reply -> approve -> mock booking). Each trip gets up to ~25 code checks: transport pick sanity, itinerary groundedness, pace and avoid rules, budget arithmetic against an independent recomputation, weather, and whether the booking matches what was approved. Two trips are deliberately broken (unsupported city, same origin and destination) to test failure handling. `n/a` checks are skipped, not passed.

### Offline fallbacks (no Gemini)

**35.3% of 17 trips pass every check; 95.7% of 345 individual checks pass.**

| Check | Pass rate | Passed / applicable | Failing trips |
| --- | --- | --- | --- |
| `approval_blocked_for_broken_plan` | 0.0% | 0/2 | t16, t17 |
| `booking.matches_approved_plan` | 100.0% | 15/15 |  |
| `budget.matches_recomputed_total` | 100.0% | 15/15 |  |
| `budget.parts_add_up` | 100.0% | 15/15 |  |
| `budget.produced` | 100.0% | 15/15 |  |
| `budget.status_correct` | 100.0% | 15/15 |  |
| `budget.suggestions_close_gap` | 33.3% | 1/3 | t05, t11 |
| `budget.useful_suggestions` | 100.0% | 3/3 |  |
| `budget.uses_picked_mode` | 100.0% | 15/15 |  |
| `errors_shown_to_user` | 50.0% | 1/2 | t17 |
| `graph.no_agent_errors` | 100.0% | 15/15 |  |
| `graph.no_crash` | 100.0% | 2/2 |  |
| `graph.reaches_approval` | 100.0% | 15/15 |  |
| `itinerary.cost_from_sources` | 100.0% | 15/15 |  |
| `itinerary.covers_interests` | 91.7% | 11/12 | t04 |
| `itinerary.fits_pace_hours` | 100.0% | 15/15 |  |
| `itinerary.grounded_in_kb` | 100.0% | 15/15 |  |
| `itinerary.no_empty_days` | 66.7% | 10/15 | t02, t03, t07, t08, t12 |
| `itinerary.no_repeats` | 100.0% | 15/15 |  |
| `itinerary.produced` | 100.0% | 15/15 |  |
| `itinerary.rain_aware` | 0.0% | 0/1 | t09 |
| `itinerary.respects_avoid` | 100.0% | 1/1 |  |
| `itinerary.text_matches_sources` | 100.0% | 15/15 |  |
| `parse.matches_label` | 100.0% | 15/15 |  |
| `preferences.mode_matches_label` | 100.0% | 15/15 |  |
| `respond.amounts_kept_verbatim` | n/a | 0/0 |  |
| `transport.honours_requested_mode` | 100.0% | 4/4 |  |
| `transport.pick_bookable_now` | 80.0% | 12/15 | t05, t09, t12 |
| `transport.pick_not_dominated` | 100.0% | 15/15 |  |
| `weather.alerts_complete` | 100.0% | 15/15 |  |
| `weather.season_matches_climate` | 100.0% | 15/15 |  |

Latency per trip (plan, without approval): p50 0.015 s, p95 0.024 s, max 0.024 s. Gemini per trip: 0 calls (0 failed in total), 0 input + 0 output tokens, about $0.0000.

<details><summary>Every failed check with details</summary>

- `t02` [happy_path, history]: **itinerary.no_empty_days**: days with no planned place: [3]
- `t03` [group, packed]: **itinerary.no_empty_days**: days with no planned place: [4]
- `t04` [mode_request, nonstop]: **itinerary.covers_interests**: 1/2 interests covered; missing ['food']
- `t05` [mode_request, short_route, tight_budget]: **transport.pick_bookable_now**: train 22955: Booking opens 04 Jan; **budget.suggestions_close_gap**: savings Rs 5,000 vs over by Rs 5,770
- `t07` [mode_request, impossible_mode]: **itinerary.no_empty_days**: days with no planned place: [4]
- `t08` [luxury]: **itinerary.no_empty_days**: days with no planned place: [3]
- `t09` [monsoon]: **transport.pick_bookable_now**: train 10168: Booking opens 15 May; **itinerary.rain_aware**: outdoor on rainy days: day 3: Palolem Beach
- `t11` [very_tight_budget]: **budget.suggestions_close_gap**: savings Rs 24,100 vs over by Rs 39,020
- `t12` [long_trip, family]: **transport.pick_bookable_now**: train 12251: Booking opens 30 Dec; **itinerary.no_empty_days**: days with no planned place: [5, 6]
- `t16` [unsupported_city, direct_request]: **approval_blocked_for_broken_plan**: status AWAITING_APPROVAL: user can still approve and 'book' this plan
- `t17` [same_city, direct_request]: **errors_shown_to_user**: no agent reported a problem; **approval_blocked_for_broken_plan**: status AWAITING_APPROVAL: user can still approve and 'book' this plan

</details>

