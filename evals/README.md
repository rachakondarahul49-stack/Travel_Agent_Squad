# Evals

Honest numbers for Travel Tutor: labelled test sets, code checks and an LLM judge.
Real metrics, failures included. The latest reports are in [`reports/`](reports/).

## Run it

```bash
pip install -r requirements-dev.txt
python -m evals --offline      # no key needed, about 1 second: measures the rule-based fallbacks
python -m evals                # with GEMINI_API_KEY in .env: adds Gemini columns, the LLM judge, cost and latency
python -m evals --rpm 10       # free-tier key: at most 10 Gemini calls a minute (about 130 calls, ~13 min)
```

With `DATABASE_URL` set too (and `python seed_rag.py` run once), retrieval is also measured on Supabase pgvector.
Each run writes `reports/<offline|gemini>.md`, `.html` (open in a browser for the demo) and `.json`.
The app shows the latest committed report under "How well does it work?" (the Gemini report if there is one).

## What is measured

| Area | Data | Metrics |
| --- | --- | --- |
| Chat parsing (`parser.py`) | `data/parser.jsonl`, 28 messages | whole-case exact match, plannable requests parsed, incomplete/invalid caught, right follow-up question, per-field accuracy |
| Preferences agent | `data/preferences.jsonl`, 25 messages | exact match, per-field accuracy, interests/avoid precision, recall, F1, negation cases |
| RAG retrieval | `data/retrieval.jsonl`, 30 questions with labelled places | hit@1, hit@3, recall@3, precision@3, MRR; local keyword vs pgvector |
| Whole system | `data/trips.jsonl`, 17 chat requests (2 deliberately broken) | ~25 code checks per trip (below), trips passing every check, latency p50/p95, Gemini calls, tokens and cost per trip |
| LLM judge (Gemini) | every trip + 3 control plans | relevance and feasibility 1-5, reply faithful to plan data; controls show whether the judge can tell good from bad |

End-to-end checks, all recomputed independently of the agents:

- **transport**: honours "by train/bus/flight"; pick is not beaten by an option that is cheaper, faster, bookable and as comfortable; pick is bookable today
- **itinerary**: every place comes from the destination's knowledge base (no invented places), text matches sources, no repeats, fits the pace's hours, respects "avoid", covers the user's interests, no empty days, cost equals the sources' cost, no outdoor-only places on rainy days
- **budget**: parts add up; total matches a recomputation from the raw agent outputs; counts the picked mode; status and difference are right; when over budget, tips exist and say how much they save, and whether they close the gap
- **weather**: weather, visa, safety and food alerts present; seasonal warning matches the climate data
- **reply**: every rupee amount in the plan appears verbatim in Gemini's rewrite (money is never computed by the LLM)
- **approval**: the booking matches the plan the user approved; broken plans (unknown city) are not offered for approval

## Adding cases

Add a line to the right `data/*.jsonl` file. Label what a careful human would expect, not what the code does today;
a failing case is a finding, not a bug in the eval. Relative dates ("tomorrow", "Dec 24") are labelled against
`TODAY = 2026-12-09` in `run.py`, which the parser is given as today's date.
`tests/test_evals.py` checks the files are well formed and that the suite runs offline and in Gemini mode (with a fake model).
