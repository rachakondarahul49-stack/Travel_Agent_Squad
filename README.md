---
title: Travel Tutor
emoji: 🧳
colorFrom: indigo
colorTo: blue
sdk: gradio
sdk_version: 6.33.0
python_version: "3.12"
app_file: app.py
pinned: false
short_description: Multi-agent trip planner for Indian cities (sign-in required)
---

# Travel Tutor

Travel Tutor is a multi-agent travel planner built by the Travel Agent Squad (this repository).

## Squad
- TL: Rachakonda Rahul (Architecture & Integration)
- Marigadda Sathwika — Flight Search & Booking
- Donthi Sumegha Reddy — Hotel Search & Booking
- Dubbaka Sanjana — Itinerary Planner (RAG)
- Gundla Sriharsha — Budget & Expense Estimator
- Singarapu Jayasree — User Preference Agent
- Bhavya Neeradi — Weather & Local Info
- Butti Srimannarayana — Orchestrator / Chat Interface

## Work Breakdown Structure (v1)

| # | Module | Owner | Domain | Data Needed | Tools | Output |
|---|--------|-------|--------|--------------|-------|--------|
| 1 | Flight Search & Booking | Sathwika | Find/compare flights for dates & route | Flight schedules, prices | Skyscanner/Amadeus API (or mock) | Ranked flight options |
| 2 | Hotel Search & Booking | Sumegha Reddy | Find hotels matching budget/preferences | Hotel listings, ratings | Booking.com/Places API (or mock) | Ranked hotel options |
| 3 | Itinerary Planner (RAG) | Sanjana | Day-wise plans from destination knowledge | Destination guides, attractions | ChromaDB + RAG | Day-wise itinerary |
| 4 | Budget & Expense Estimator | Sriharsha | Estimate trip cost, flag overruns | Flight/hotel/activity prices | Calculator tool, LLM | Cost breakdown |
| 5 | User Preference Agent | Jayasree | Capture & apply preferences | User inputs | LLM + memory | Personalized filters |
| 6 | Weather & Local Info | Bhavya | Weather, visa, safety info | Weather API, visa data | Web search/weather API | Contextual alerts |
| 7 | Orchestrator / Chat Interface | Srimannarayana | Route queries, combine results | Outputs from 1-6 | LangChain/CrewAI | Unified chat response |

## Quick start
```bash
pip install -r requirements-dev.txt
cp .env.example .env    # add your GEMINI_API_KEY (optional for tests)
pytest -q
python app.py           # http://localhost:7860
```
Open http://localhost:7860, create an account (sign-in is required everywhere, including the REST API), then try it in the Chat tab: *"Plan a relaxed veg trip from Hyderabad to Goa on 10 Jan for 3 days, 2 people, budget 40k"*.

| Agent | What it does now | Data source |
| --- | --- | --- |
| Preferences | Gemini structured extraction, keyword parser fallback | User message |
| Flights | Searches and ranks by price + travel time, non-stop filter | Simulated schedule from real city distances (no free flight API) |
| Train & bus compare | Adds trains (IRCTC classes SL/3A/2A/1A/CC/EC, Rajdhani, Shatabdi, Vande Bharat) and buses (state RTCs and private operators, sleeper/seater) next to the flights, then picks the best mode door to door for your class, budget and trip length, or the mode you ask for ("by train") | Simulated timetable from real distances and published fare rules (no free IRCTC/redBus API) |
| Hotels | Ranks by rating, class fit, area vs. interests, budget cap | Simulated inventory with real brands/areas |
| Weather & Local Info | Live forecast alerts, seasonal fallback, visa/safety/food tips | Open-Meteo (free, no key) + knowledge base |
| Itinerary (RAG) | Retrieves places, Gemini plans days (only retrieved places), greedy fallback, rain-aware | Knowledge base of 10 cities, Supabase pgvector or local search |
| Budget | Full cost incl. food and local travel, over/under status, concrete savings (e.g. "take the train instead") | Other agents' results |
| Orchestrator | Parses free-text chat, asks for missing details, runs the graph, waits for approval before booking the chosen flight, train or bus | All of the above |

Supported cities: Goa, Jaipur, Delhi, Mumbai, Hyderabad, Bengaluru, Kochi, Udaipur, Varanasi, Chennai
(add more in `travel_agents/data/destinations.py`). See [CONTRIBUTING.md](CONTRIBUTING.md) to change an agent.
Architecture and how it maps to the deployment guide: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
Hosting on Hugging Face Spaces with login: [docs/DEPLOY.md](docs/DEPLOY.md).
New to the code? Start with your agent's guide in [docs/onboarding](docs/onboarding/README.md).
