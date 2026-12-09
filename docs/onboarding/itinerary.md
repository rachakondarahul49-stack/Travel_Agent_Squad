# Itinerary Planner (RAG): guide for Sanjana (issue #3)

**Files:** `travel_agents/agents/itinerary.py`, `travel_agents/rag.py`, `seed_rag.py`,
knowledge base in `travel_agents/data/destinations.py`
**Run your tests:** `pytest -q -k "itinerary or retriever or knowledge"`

## What it does today
1. **Retrieve.** `get_retriever()` uses Supabase pgvector with Gemini embeddings when both
   `GEMINI_API_KEY` and `DATABASE_URL` are set (same pattern as sir's deployment guide), or a
   local keyword search otherwise. It returns up to 12 places in the destination, skipping tags
   the user wants to avoid.
2. **Plan.** With Gemini, `llm_plan()` asks the model to assign place **ids** to days. Ids it
   invents are dropped, so it cannot make up places. Without Gemini, `greedy_plan()` fills each
   day up to the pace limit (6, 8 or 10 hours; arrival and departure days get half), putting
   indoor places first on rainy days (from the weather agent).
3. **Cost.** Activity costs come from the documents, never from the LLM.

## Where it fits
Waits for preferences, flights, hotels and weather. **Budget** sums `est_cost_inr` per day.

## Improvements you can own
1. **Grow the knowledge base.** Add 2-3 cities or more places per city, then re-run
   `python seed_rag.py`. The `test_knowledge_base_complete` test checks each entry.
2. **Better local retrieval.** Replace keyword overlap with embeddings stored in ChromaDB
   (taught in class) as the offline option, and compare results.
3. **Evals (sir's Aug 19 session).** Build a small eval set of 10 trips and check: no repeated
   places, hours within pace, rainy days indoor, and an LLM-as-judge score for how well each
   plan matches interests.

## Questions to be ready for in review
- How does the agent stop Gemini from inventing places?
- What happens if the database is down?
