# Architecture

Built on the same stack and pattern as the deployment guide (incident triage agent):
Gemini + LangGraph + Postgres checkpointing + human approval + FastAPI/Gradio on Hugging Face Spaces.

```
User (Gradio UI / REST /plan)
        |
   preferences            (Jayasree, #5)
   /     |     \
flights hotels weather    (Sathwika #1, Sumegha #2, Bhavya #6)  run in parallel
   \     |     /
    itinerary  (RAG)      (Sanjana, #3)
        |
     budget               (Sriharsha, #4)
        |
     respond              (orchestrator, Srimannarayana #7: Gemini writes the reply)
        |
  ** PAUSE: human approves or rejects (/approve) **
        |
      book                (sensitive step, mocked for now)
```

## How it maps to the deployment guide

| Guide (incident agent) | Travel Agent Squad |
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
Suggested table, following the guide's pattern (768-dim Gemini embeddings):
```sql
create extension if not exists vector;
create table if not exists destination_docs (
    id bigserial primary key,
    content text not null,
    metadata jsonb default '{}'::jsonb,   -- e.g. {"city": "Goa", "type": "attraction"}
    embedding vector(768)
);
```
Sir's sessions also used ChromaDB; either is fine for prototyping, as long as `itinerary.run`
keeps the same output.

## Run it
```bash
pytest -q                      # tests, no keys needed
python -m travel_agents.cli    # one trip in the terminal
python app.py                  # UI at http://localhost:7860, API docs at /docs
```
