# Onboarding: own your agent

The squad's starter code (PRs #8 and #9) gives every agent a working first version, so the
whole product runs end to end. **Your job is to own your agent from here**: understand it,
improve it, and ship your improvements in your own PRs.

| Agent | Owner | Issue | Guide |
| --- | --- | --- | --- |
| Flight Search & Booking | Sathwika | #1 | [flights.md](flights.md) |
| Hotel Search & Booking | Sumegha Reddy | #2 | [hotels.md](hotels.md) |
| Itinerary Planner (RAG) | Sanjana | #3 | [itinerary.md](itinerary.md) |
| Budget & Expense Estimator | Sriharsha | #4 | [budget.md](budget.md) |
| User Preference Agent | Jayasree | #5 | [preferences.md](preferences.md) |
| Weather & Local Info | Bhavya | #6 | [weather.md](weather.md) |
| Orchestrator / Chat Interface | Srimannarayana | #7 | [orchestrator.md](orchestrator.md) |

## First hour (everyone)
1. Set up and run the tests (see [CONTRIBUTING.md](../../CONTRIBUTING.md)). All tests should pass.
2. Run the app: `python app.py`, open http://localhost:7860, and plan a trip in the Chat tab.
   Find your agent's output in the answer.
3. Read `travel_agents/contracts.py` (the shared contract) and your agent's file top to bottom.
4. Write your agent's **job description** in your issue (sir's rule): what data it needs, which
   tools it uses, what it outputs. Use the docstring at the top of your file as a starting point.
5. Pick one improvement from your guide, make a branch `feat/<agent>-<idea>`, and open a PR
   that says `Closes #<your issue>` only when the issue's goal is met (otherwise `Part of #<issue>`).

## Rules that keep the team unblocked
- Keep `run(state) -> AgentResult` and your output type in `OUTPUT_TYPES` unchanged. Need a new
  field? Ask Rahul (TL) first, since every agent depends on `contracts.py`.
- Every change comes with a test. CI runs `pytest` on every PR.
- Never commit `.env` or keys.
