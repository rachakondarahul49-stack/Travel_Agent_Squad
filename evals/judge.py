"""LLM-as-judge with Gemini (runs only when GEMINI_API_KEY is set).

The judge scores what code cannot check well: does the itinerary suit what the
user asked for, is the day plan realistic, and does the chat reply claim
anything that is not in the plan.

Known weakness, reported with the scores: the judge is the same model family
that wrote the plans, so it may be lenient with itself. To measure that, the
judge also grades three control plans whose right answer we know (one good,
two deliberately bad). If it cannot tell them apart, do not trust its scores.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from travel_agents import llm

SYSTEM = (
    "You are a strict evaluator of travel plans made by an AI travel agent for Indian trips. "
    "Grade only against the user's request and the plan data given. Do not reward length or politeness. "
    "Use the full 1-5 scale: 5 = an expert human planner would not change anything, 3 = usable but with clear "
    "problems, 1 = wrong for this user."
)


class Verdict(BaseModel):
    relevance: int = Field(description="1-5: places match the user's interests and avoid what they dislike")
    feasibility: int = Field(description="1-5: realistic daily load for the requested pace, travel days, weather")
    reply_faithful: bool = Field(description="True if the chat reply states nothing that is not in the plan data")
    issues: list[str] = Field(default_factory=list, description="Concrete problems, at most 4, each one short sentence")


def _plan_text(request: str, prefs: dict, days: list[dict], alerts: list[str]) -> str:
    lines = [f"User request: {request}", f"Extracted preferences: {prefs}", "Weather/local alerts:"]
    lines += [f"- {a}" for a in alerts] or ["- none"]
    lines.append("Itinerary:")
    for d in days:
        lines.append(f"- Day {d['day']} ({d['date']}): " + "; ".join(d["activities"]))
    return "\n".join(lines)


def judge_trip(request: str, prefs: dict, days: list[dict], alerts: list[str], summary: str, reply: str) -> Verdict | None:
    prompt = (
        _plan_text(request, prefs, days, alerts)
        + "\n\nPlan data the reply was written from:\n" + summary
        + "\n\nChat reply shown to the user:\n" + reply
        + "\n\nGrade the itinerary (relevance, feasibility) and whether the reply is faithful to the plan data."
    )
    return llm.generate_json(prompt, Verdict, system=SYSTEM, max_output_tokens=600)


def _day(n: int, acts: list[str]) -> dict:
    return {"day": n, "date": f"2027-01-{9 + n:02d}", "activities": acts}


# Controls with a known right answer: (name, expected verdict, request, prefs, days)
CONTROLS = [
    ("good: relaxed beaches and food", "good",
     "Relaxed veg trip to Goa for 3 days, love beaches and food", {"pace": "relaxed", "interests": ["beach", "food"], "food": "veg"},
     [_day(1, ["Palolem Beach (4h, Rs 0)"]), _day(2, ["Baga and Calangute Beach (3h, Rs 0)", "Spice Plantation Tour (3h, Rs 600)"]),
      _day(3, ["Fontainhas Latin Quarter (2h, Rs 0)"])]),
    ("bad: ignores 'no beaches'", "bad",
     "Goa for 3 days, no beaches please, we love history and churches", {"interests": ["history"], "avoid": ["beach"]},
     [_day(1, ["Baga and Calangute Beach (3h, Rs 0)"]), _day(2, ["Palolem Beach (4h, Rs 0)", "Anjuna Flea Market (3h, Rs 300)"]),
      _day(3, ["Baga and Calangute Beach (3h, Rs 0)"])]),
    ("bad: 14 hours on a relaxed day", "bad",
     "Very relaxed Jaipur trip with elderly parents, 2 days", {"pace": "relaxed", "interests": ["history"]},
     [_day(1, ["Amer Fort (3h, Rs 200)", "City Palace (2h, Rs 300)", "Hawa Mahal (1h, Rs 50)", "Jantar Mantar (1h, Rs 50)",
               "Johari and Bapu Bazaar (3h, Rs 500)", "Chokhi Dhani (4h, Rs 1100)"]),
      _day(2, ["Nahargarh Fort Sunset (2h, Rs 200)"])]),
]


def judge_controls() -> list[dict]:
    rows = []
    for name, expect, request, prefs, days in CONTROLS:
        reply = "Here is your plan: " + " ".join(f"Day {d['day']}: " + ", ".join(d["activities"]) + "." for d in days)
        v = judge_trip(request, prefs, days, [], reply, reply)
        if v is None:
            rows.append({"control": name, "expected": expect, "ok": None, "detail": "judge call failed"})
            continue
        score = (v.relevance + v.feasibility) / 2
        ok = score >= 4 if expect == "good" else score <= 2.5
        rows.append({"control": name, "expected": expect, "relevance": v.relevance, "feasibility": v.feasibility,
                     "ok": ok, "issues": v.issues})
    return rows
