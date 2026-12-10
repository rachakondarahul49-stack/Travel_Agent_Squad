"""User Preference Agent. Owner: Jayasree (issue #5).

Job: turn the user's free-text wishes into structured preferences that the
other agents use as filters.

Reads: state.request.raw_message
Returns: AgentResult(data=Preferences)
How: Gemini structured output (JSON schema = Preferences). Without a key, or if
Gemini fails, a keyword parser gives a best-effort result.
"""
import re

from travel_agents import llm
from travel_agents.contracts import AgentResult, Preferences, Status, TripState

NAME = "preferences"

INTERESTS = {
    "beach": ["beach", "sea", "coast"],
    "food": ["food", "eat", "cuisine", "street food", "foodie"],
    "history": ["history", "historic", "fort", "palace", "heritage", "monument"],
    "nature": ["nature", "garden", "waterfall", "backwater", "wildlife", "park"],
    "nightlife": ["nightlife", "party", "club", "pub"],
    "shopping": ["shopping", "shop", "market", "bazaar"],
    "temple": ["temple", "spiritual", "pilgrimage", "church", "religious"],
    "trek": ["trek", "hike", "hiking", "adventure"],
    "culture": ["culture", "dance", "museum", "art", "crafts"],
    "views": ["views", "sunset", "sunrise", "scenic"],
}

SYSTEM = (
    "You extract travel preferences from a user's message. Use only these interest tags: "
    + ", ".join(INTERESTS)
    + ". hotel_class is one of budget, mid, luxury. pace is one of relaxed, moderate, packed. "
    "food is 'veg', 'non-veg', 'jain' or null. Put things the user wants to skip in avoid, using the same tags. "
    "travel_mode is flight, train or bus only if the user says how they want to travel, otherwise any. "
    "If something is not mentioned, use the default."
    '\n\nUser message: Two days in Goa with a total budget of ₹40,000.'
    '\nPreferences: {"food":null,"hotel_class":"mid","pace":"moderate",'
    '"interests":[],"nonstop_only":false,"travel_mode":"any","avoid":[]}'
    '\n\nUser message: We eat Jain food, want a five-star stay, and want to take it easy.'
    '\nPreferences: {"food":"jain","hotel_class":"luxury","pace":"relaxed",'
    '"interests":[],"nonstop_only":false,"travel_mode":"any","avoid":[]}'
    '\n\nUser message: Let’s go by train and visit old forts, but skip the hikes.'
    '\nPreferences: {"food":null,"hotel_class":"mid","pace":"moderate",'
    '"interests":["history"],"nonstop_only":false,"travel_mode":"train","avoid":["trek"]}'
    '\n\nUser message: Direct flights only, a hostel, and as many museums as we can fit in.'
    '\nPreferences: {"food":null,"hotel_class":"budget","pace":"packed",'
    '"interests":["culture"],"nonstop_only":true,"travel_mode":"flight","avoid":[]}'
)


def _has(text: str, words) -> bool:
    return any(re.search(rf"\b{re.escape(w)}", text) for w in words)


def parse_keywords(message: str) -> Preferences:
    text = message.lower()
    food = None
    if _has(text, ["jain"]):
        food = "jain"
    elif _has(text, ["non-veg", "non veg", "nonveg"]):
        food = "non-veg"
    elif _has(text, ["veg", "vegetarian", "vegan"]):
        food = "veg"

    if _has(text, ["luxury", "5 star", "five star", "premium", "better hotel", "nicer hotel", "upgrade"]):
        hotel_class = "luxury"
    elif _has(text, ["cheap", "less expensive", "backpack", "hostel", "low cost", "on a budget", "budget trip", "budget hotel", "budget stay"]):
        hotel_class = "budget"
    else:
        hotel_class = "mid"

    if _has(text, ["relax", "slow", "chill", "laid back", "elderly", "parents", "kids"]):
        pace = "relaxed"
    elif _has(text, ["packed", "fast", "see everything", "as much as possible"]):
        pace = "packed"
    else:
        pace = "moderate"

    avoid, interests = [], []
    for tag, words in INTERESTS.items():
        if any(re.search(rf"\b(no|avoid|skip|not into|without|hate)\s+(\w+\s+)?{re.escape(w)}", text) for w in words):
            avoid.append(tag)
        elif _has(text, words):
            interests.append(tag)

    nonstop = _has(text, ["non-stop", "nonstop", "direct flight", "no layover", "no stops"])
    return Preferences(food=food, hotel_class=hotel_class, pace=pace, interests=interests,
                       nonstop_only=nonstop, avoid=avoid, travel_mode=parse_travel_mode(text))


_SWITCH = r"\b(switch|change|go|travel|move)( it)? (to|by|via) (a |the )?"

TRAVEL_MODES = {
    "train": [_SWITCH + r"(train|rail)", r"\bby (train|rail)\b", r"\btrains? only\b", r"\btrain (journey|trip|ride|travel)\b", r"\birctc\b",
              r"\b(take|prefer|want) (a |the )?train\b", r"\brajdhani\b", r"\bvande bharat\b", r"\bshatabdi\b"],
    "bus": [_SWITCH + r"bus", r"\bby (road|bus)\b", r"\bbus(es)? only\b", r"\b(sleeper|volvo|overnight) bus\b",
            r"\b(take|prefer|want) (a |the )?bus\b"],
    "flight": [_SWITCH + r"(flight|plane|air)", r"\bby (air|flight|plane)\b", r"\bflights? only\b", r"\b(want|prefer) to fly\b", r"\bfly(ing)? (there|to)\b",
               r"\bnon-?stop flights?\b", r"\bdirect flights?\b"],
}


def parse_travel_mode(text: str) -> str:
    """'by train', 'sleeper bus', 'flights only' ... -> train / bus / flight, else 'any'."""
    text = text.lower()
    for mode, patterns in TRAVEL_MODES.items():
        if any(re.search(p, text) for p in patterns):
            return mode
    return "any"


def _clean(p: Preferences) -> Preferences:
    p.interests = [i for i in dict.fromkeys(p.interests) if i in INTERESTS and i not in p.avoid]
    p.avoid = [a for a in dict.fromkeys(p.avoid) if a in INTERESTS]
    if p.hotel_class not in ("budget", "mid", "luxury"):
        p.hotel_class = "mid"
    if p.pace not in ("relaxed", "moderate", "packed"):
        p.pace = "moderate"
    p.travel_mode = (p.travel_mode or "any").lower()
    if p.travel_mode not in ("any", "flight", "train", "bus"):
        p.travel_mode = "any"
    return p


def run(state: TripState) -> AgentResult:
    message = state.request.raw_message.strip()
    if not message:
        return AgentResult(agent=NAME, data=Preferences())
    prefs = llm.generate_json(f"User message: {message}", Preferences, system=SYSTEM)
    if prefs is not None:
        return AgentResult(agent=NAME, data=_clean(prefs))
    return AgentResult(agent=NAME, status=Status.OK, data=_clean(parse_keywords(message)),
                       errors=["Gemini unavailable: used keyword parser"] if llm.has_key() else [])
