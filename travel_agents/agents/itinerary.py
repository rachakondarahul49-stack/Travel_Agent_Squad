"""Itinerary Planner (RAG). Owner: Sanjana (issue #3).

Reads: state.request (destination, dates), state.preferences (pace, interests),
       weather alerts via state.data("weather")
Returns: AgentResult(data=list[DayPlan])
"""
from datetime import timedelta

from travel_agents.contracts import AgentResult, DayPlan, TripState

NAME = "itinerary"

_PER_DAY = {"relaxed": 2, "moderate": 3, "packed": 4}


def run(state: TripState) -> AgentResult:
    # MOCK: replace with ChromaDB retrieval over destination guides + LLM planning.
    req, prefs = state.request, state.preferences
    interests = prefs.interests or ["sightseeing"]
    n = _PER_DAY.get(prefs.pace, 3)
    days = []
    for i in range((req.end_date - req.start_date).days + 1):
        acts = [f"{interests[(i + k) % len(interests)].title()} spot {k + 1} in {req.destination}" for k in range(n)]
        days.append(DayPlan(day=i + 1, date=req.start_date + timedelta(days=i), activities=acts, est_cost_inr=800 * n))
    return AgentResult(agent=NAME, data=days, is_mock=True)
