# How we work

## Setup (once)
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Mac/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env      # Mac/Linux: cp .env.example .env, then add your GEMINI_API_KEY
pytest -q                   # everything should pass before you change anything
```

## Your agent
1. Your code lives in `travel_agents/agents/<your_agent>.py`. Your issue number is at the top of the file.
2. Keep the signature `run(state: TripState) -> AgentResult` and return the output model listed in
   `travel_agents/contracts.py` (`OUTPUT_TYPES`). The orchestrator relies on it.
3. Replace the `# MOCK` block with real logic step by step. Set `is_mock=False` when you return real data.
4. Read other agents' results only with `state.data("<agent>")`. Never call another agent directly.
5. Call Gemini only through `travel_agents.llm.generate(...)`. It returns `None` when there is no key,
   so always have a fallback.
6. Put any external call (API, DB) behind a timeout, and return `Status.PARTIAL` or `Status.ERROR`
   with a message instead of raising.

## Branches and PRs
- One branch per issue: `feat/<agent>-<short-name>`, e.g. `feat/flights-amadeus`.
- Small PRs. Each PR: what changed, how you tested it, and `Closes #<issue>`.
- Add tests in `tests/test_agents.py` (or a new `tests/test_<agent>.py`). CI runs `pytest` on every PR.
- Do not change `contracts.py` without the TL's review: every agent depends on it.
- Never commit `.env`, keys or passwords.
