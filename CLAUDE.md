# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Travel Agent Squad: a multi-agent trip planner (Indian cities, prices in INR) built as a team course project. Seven agents, each owned by one teammate with one GitHub issue (owner and issue number are in each agent module's docstring and in README.md). Stack: Gemini (`google-genai`) + LangGraph + optional Supabase Postgres (checkpointing and pgvector RAG) + FastAPI/Gradio, targeted at Hugging Face Spaces.

## Commands

```bash
pip install -r requirements-dev.txt
cp .env.example .env                 # GEMINI_API_KEY optional; DATABASE_URL optional
pytest -q                            # whole suite; needs no keys or network (CI runs this on Python 3.12)
pytest -q tests/test_graph.py        # one file
pytest -q tests/test_agents.py -k flights   # tests matching a name
python -m travel_agents.cli --origin Hyderabad --destination Goa --start 2027-01-10 --days 3   # one trip in the terminal
python app.py                        # Gradio UI at http://localhost:7860, FastAPI docs at /docs
python seed_rag.py                   # once, only with GEMINI_API_KEY + DATABASE_URL: loads pgvector table
```

There is no linter or formatter configured. `pytest.ini` restricts collection to `tests/`, so `budget_estimator/` (an earlier standalone prototype using bare `from calculator import ...`) is not collected; the real budget agent is `travel_agents/agents/budget.py`.

## Architecture

Flow (`travel_agents/graph.py`, LangGraph `StateGraph`):

```
START -> preferences -> flights | hotels | weather (parallel) -> itinerary -> budget -> respond -> [interrupt] -> book -> END
```

- **Shared contract** (`travel_agents/contracts.py`): every agent is `run(state: TripState) -> AgentResult`, with `AgentResult.data` of the type in `OUTPUT_TYPES[agent]`. Agents read earlier agents' output only via `state.data("<agent>")`, which re-validates the data (checkpointing may have turned models into dicts) and returns `None` for missing or `ERROR` results. Agents never mutate state or call each other. Changing `contracts.py` needs TL review since every agent depends on it. If you add a contract type, also add it to the `make_serde()` allowlist in `graph.py` or it won't load back from checkpoints.
- **Registry**: `travel_agents/agents/__init__.py` `REGISTRY` maps names to `run`; `graph.py` wraps each in `_agent_node`, which catches exceptions and turns them into `Status.ERROR` results so one agent can't crash the trip. `results` is merged across parallel branches via a reducer. The `preferences` result is also copied to `state.preferences`.
- **Human approval**: compiled with `interrupt_before=["book"]`. `book` is the only sensitive step and is a mock. `travel_agents/service.py` holds `plan` / `decide` / `chat`, shared by `app.py` (REST `/plan`, `/chat`, `/approve` + Gradio) and `cli.py`. Status is `AWAITING_APPROVAL` when the graph is paused before `book`.
- **Login** (`travel_agents/auth.py`): `AuthMiddleware` in `app.py` requires a signed-in user for every route except `/login`, `/signup`, `/logout`, `/healthz`. Users are in table `tt_users` (Postgres when `DATABASE_URL` is set, else SQLite at `USERS_DB`), passwords as salted scrypt hashes, session in an HMAC-signed cookie. REST thread ids are prefixed with the username (`scoped`). Tests sign up through `TestClient` (see `tests/test_app.py`). Hosting steps: `docs/DEPLOY.md`; `.github/workflows/deploy-space.yml` pushes `main` to the Space when `HF_TOKEN`/`HF_SPACE` are set.
- **Chat parsing** (`travel_agents/parser.py`): Gemini structured extraction with a regex/rules fallback. Missing fields return `NEEDS_INFO`; partial parses are kept per thread in module-level dicts in `service.py` (in-memory, not checkpointed).
- **Checkpointer**: `InMemorySaver` by default, `PostgresSaver` when `DATABASE_URL` is set. State is keyed by `thread_id`.
- **LLM access**: only through `travel_agents/llm.py` (`generate`, `generate_json`). Both return `None` when there is no `GEMINI_API_KEY` or the call fails, so every LLM use must have a deterministic fallback. Model defaults to `gemini-3.5-flash-lite`, overridable via `GEMINI_MODEL`.
- **RAG** (`travel_agents/rag.py`): knowledge base comes from `travel_agents/data/destinations.py` (supported cities live there; add cities there). Uses Supabase pgvector (`destination_docs`, 768-dim Gemini embeddings) when configured, else local search over the same docs. The itinerary agent lets Gemini pick only among retrieved doc ids so it can't invent places.
- **Money is never computed by the LLM**: budget totals, itinerary costs and suggestions come from deterministic code and documents; `respond` asks Gemini to rewrite `summary_text()` keeping numbers verbatim.
- **Data sources**: flights and hotels are simulated (set `is_mock=True`); weather uses live Open-Meteo through `travel_agents/util.http_get_json` with a seasonal fallback.

## Conventions for agent changes (from CONTRIBUTING.md)

- Keep the `run` signature and output type; set `is_mock=True` when returning simulated data.
- Put external calls (API, DB) behind a timeout and return `Status.PARTIAL`/`Status.ERROR` with a message instead of raising.
- Tests must stay offline: `tests/conftest.py` autouse fixture unsets `GEMINI_API_KEY`/`DATABASE_URL` and stubs `http_get_json` (including the copy imported into `agents.weather`). If a new agent imports `http_get_json` directly, stub it there too. Shared fixture: `request_goa`.
- Branches: `feat/<agent>-<short-name>`; PRs describe what changed and how it was tested, with `Closes #<issue>`.
- Per-agent onboarding guides: `docs/onboarding/<agent>.md`. Architecture and mapping to the instructor's deployment guide: `docs/ARCHITECTURE.md`.
