# Orchestrator / Chat Interface: guide for Srimannarayana (issue #7)

**Files:** `travel_agents/graph.py` (LangGraph workflow), `travel_agents/parser.py` (chat to
TripRequest), `travel_agents/service.py` (plan/approve/chat), `app.py` (FastAPI + Gradio)
**Run your tests:** `pytest -q tests/test_graph.py tests/test_app.py tests/test_parser_rag.py`

## What it does today
1. **Parse.** `parse_message()` turns chat text into a `TripRequest` with Gemini structured
   output, filling gaps with rules. If origin, destination or start date is missing, the chat
   asks for it and remembers earlier turns.
2. **Run the graph.** preferences, then flights, hotels and weather in parallel (the
   transport agent compares the flights with trains and buses right after flights), then
   itinerary, budget and respond. Any agent that crashes becomes an error result instead of
   stopping the trip.
3. **Human in the loop.** The graph pauses before `book` (`interrupt_before=["book"]`), exactly
   like `sensitive_tools` in sir's deployment guide. "approve" books (mock), "reject" cancels.
4. **State.** Checkpointed per `thread_id`, in memory or in Supabase Postgres when
   `DATABASE_URL` is set.

## Improvements you can own
1. **Deploy to Hugging Face Spaces** (sir's next session). Follow section 11 of the guide, set
   the secrets, and add the Space link to the README.
2. **Change requests mid-chat.** Let users say "make it cheaper" or "add a day" after a plan:
   update the request and re-run only the agents that need it.
3. **Streaming progress.** Show "Searching flights... Planning days..." in the Gradio chat
   using LangGraph's `stream()` instead of waiting for the whole plan.

## Questions to be ready for in review
- How does the human approval step work, and where is the state stored?
- Why do flights, hotels and weather run in parallel?
