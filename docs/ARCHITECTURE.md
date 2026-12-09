# Architecture

Built on the same stack and pattern as the deployment guide (incident triage agent):
Gemini + LangGraph + Postgres checkpointing + human approval + FastAPI/Gradio on Hugging Face Spaces.

```
User (Gradio chat / REST /chat or /plan)
        |
   parse message (Gemini or rules), ask for anything missing
        |
   preferences            (Jayasree, #5)
   /     |     \
flights hotels weather    (Sathwika #1, Sumegha #2, Bhavya #6)  run in parallel
   |     |     |
transport|     |          (TL: compares flights with trains and buses, picks one)
   \     |     /
    itinerary  (RAG)      (Sanjana, #3)
        |
     budget               (Sriharsha, #4)
        |
     respond              (orchestrator, Srimannarayana #7: Gemini writes the reply)
        |
  ** PAUSE: human approves or rejects (/approve) **
        |
      book                (sensitive step, mocked for now: books the picked flight, train or bus + hotel)
```

### Trains and buses (transport agent)
`travel_agents/agents/transport.py` puts the flights agent's results next to simulated trains and buses
(`travel_agents/data/transport.py`: Indian Railways classes and fare rules, train types, bus types and operators).
It ranks every option door to door, in rupees per person:

    fare + getting to the airport/station + value of time x (door-to-door time - sleep on a berth at night)

Time is worth Rs 1/min (budget), 2.5 (mid) or 5 (luxury), and Rs 1/min when flying would take more than 30%
of the per-person budget. Journeys that use more than a quarter of the trip's waking hours, waitlisted
tickets, non-AC travel for mid/luxury travellers and middle-of-the-night arrivals cost extra. Overnight
services leave the evening before so you arrive on day 1. If the user asks for a mode ("by train"),
that mode goes first and the others stay for comparison. The first option is the pick: the budget
agent counts it (`BudgetReport.transport_mode`) and `book` books it.

While a plan waits for approval, the user can switch to any other option with the **Pick** buttons in the
dashboard (or `POST /pick` with its `service_no`). `service.pick` moves that option to the top, reruns the
budget, rewrites the summary and saves it as the `respond` step, so the graph still pauses before `book`.

## How it maps to the deployment guide

| Guide (incident agent) | Travel Tutor |
| --- | --- |
| `agent.py` (state, nodes, graph) | `travel_agents/graph.py` |
| Tools (`query_service_health`, ...) | One agent module each in `travel_agents/agents/` |
| `safe_tools` vs `sensitive_tools` | All planning agents are safe; `book` is sensitive |
| `interrupt_before=["sensitive_tools"]` | `interrupt_before=["book"]` |
| `PostgresSaver` on Supabase pooler | Same, switched on by `DATABASE_URL` (in-memory otherwise) |
| `seed_rag.py` + `incident_docs` pgvector table | Itinerary agent's destination guides (see below) |
| `app.py` `/chat` + `/approve` + Gradio | `app.py` `/plan` + `/approve` + Gradio |
| Hugging Face Space, Gradio SDK, secrets | Same: set `GEMINI_API_KEY` and `DATABASE_URL` as Space secrets |

## Shared contract
See `travel_agents/contracts.py`. Every agent gets a `TripState` and returns an `AgentResult`
whose `data` has the type in `OUTPUT_TYPES`. Results are stored under the agent's name in
`state.results`, and later agents read them with `state.data("<agent>")`.

## RAG for the itinerary agent (Supabase pgvector)
`travel_agents/rag.py`. With `GEMINI_API_KEY` and `DATABASE_URL` set, run `python seed_rag.py` once:
it creates this table and loads the knowledge base with 768-dim Gemini embeddings (same pattern as the guide).
Without them, the same documents are searched locally.
```sql
create extension if not exists vector;
create table if not exists destination_docs (
    id bigserial primary key,
    content text not null,
    metadata jsonb default '{}'::jsonb,   -- e.g. {"city": "Goa", "type": "attraction"}
    embedding vector(768)
);
```
The itinerary agent only lets Gemini choose among retrieved document ids, so it cannot invent places,
and costs come from the documents, never from the LLM.

## Run it
```bash
pytest -q                      # tests, no keys needed
python -m travel_agents.cli    # one trip in the terminal
python app.py                  # UI at http://localhost:7860, API docs at /docs
```
