# Budget & Expense Estimator: guide for Sriharsha (issue #4)

**File:** `travel_agents/agents/budget.py` · **Run your tests:** `pytest -q -k budget`
Your original `budget_estimator/` folder is still in the repo; the agent reuses its rules.

## What it does today
1. Takes the chosen way to travel (`transport[0]`, a flight, train or bus, round trip ×
   travellers; `flights[0]` if the transport agent did not run), hotel (`hotels[0]`,
   nights × rooms, one room per 2 people), itinerary costs × travellers, plus food (by hotel
   class) and local transport per day.
2. `calculate_total()` and `estimate_budget()` follow your `budget_estimator` logic:
   `OVER_BUDGET` / `WITHIN_BUDGET` with the difference, or `NO_BUDGET`.
3. When over budget, suggests concrete swaps with the money saved (cheaper flight, train or bus, cheaper
   hotel, trimming the most expensive day).

## Where it fits
Runs after itinerary, reading every other agent's result. The orchestrator shows the
breakdown and tips in the reply.

## Improvements you can own
1. **Move your package in properly.** Make `budget_estimator/` importable (relative imports,
   real pytest tests instead of the print script), and have the agent call it so there is one
   source of truth.
2. **Auto-fit to budget.** When over budget, try the swaps automatically and report the
   cheapest plan that fits, not just tips.
3. **Per-person split and currency formatting.** Add per-person totals and Indian number
   formatting (1,00,000) in the summary.

## Questions to be ready for in review
- Why is money never calculated by the LLM?
- How are rooms counted for 3 travellers?
