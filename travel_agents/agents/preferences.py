"""User Preference Agent. Owner: Jayasree (issue #5).

Reads: state.request.raw_message
Returns: AgentResult(data=Preferences)
"""
from travel_agents.contracts import AgentResult, Preferences, TripState

NAME = "preferences"

# MOCK: keyword matching. Replace with an LLM call + memory of past choices.
_INTERESTS = ("beach", "food", "history", "nature", "nightlife", "shopping", "temple", "trek")


def run(state: TripState) -> AgentResult:
    text = state.request.raw_message.lower()
    prefs = Preferences(
        food="veg" if "veg" in text and "non-veg" not in text else None,
        hotel_class="luxury" if "luxury" in text else "budget" if ("cheap" in text or "budget" in text) else "mid",
        pace="relaxed" if "relax" in text else "packed" if "packed" in text else "moderate",
        interests=[i for i in _INTERESTS if i in text],
    )
    return AgentResult(agent=NAME, data=prefs, is_mock=True)
