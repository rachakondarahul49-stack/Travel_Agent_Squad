"""Itinerary Planner (RAG). Owner: Sanjana (issue #3).

Job: build a day-by-day plan using only places from the destination knowledge
base, matched to the user's interests, pace and the weather.

Reads: state.request, state.preferences, weather alerts via state.data("weather")
Returns: AgentResult(data=list[DayPlan]); each day lists the source doc ids it used

How:
1. Retrieve: pgvector (Supabase) or local search over destination documents.
2. Plan: Gemini picks and orders documents per day (it may only use retrieved
   ids, so it cannot invent places). Without Gemini, a greedy planner fills
   each day up to the pace's hour limit, putting indoor sights on rainy days.
3. Cost: activity costs come from the documents, not from the LLM.
"""
from __future__ import annotations

from datetime import timedelta

from pydantic import BaseModel

from travel_agents import llm
from travel_agents.contracts import AgentResult, DayPlan, Status, TripState
from travel_agents.data.destinations import find_city
from travel_agents.rag import Doc, get_retriever

NAME = "itinerary"
HOURS_PER_DAY = {"relaxed": 6, "moderate": 8, "packed": 10}
OUTDOOR = {"beach", "nature", "trek", "views"}


class _DayPick(BaseModel):
    day: int
    doc_ids: list[str]


def rainy_days(state: TripState) -> set:
    return {a.day for a in (state.data("weather") or []) if a.kind == "weather" and a.severity == "warning" and a.day}


def _is_outdoor(d: Doc) -> bool:
    return bool(OUTDOOR & set(d.tags)) and not ({"history", "culture", "temple", "shopping"} & set(d.tags))


def greedy_plan(docs: list[Doc], n_days: int, hours: float, rainy: list[bool]) -> list[list[Doc]]:
    remaining = list(docs)
    plan = []
    for i in range(n_days):
        limit = hours / 2 if (n_days > 1 and i in (0, n_days - 1)) else hours  # arrival / departure days
        order = sorted(remaining, key=_is_outdoor) if rainy[i] else remaining
        day, used = [], 0.0
        for d in order:
            if used + d.hours <= limit:
                day.append(d)
                used += d.hours
        for d in day:
            remaining.remove(d)
        plan.append(day)
    return plan


def llm_plan(docs: list[Doc], n_days: int, hours: float, rainy: list[bool], state: TripState) -> list[list[Doc]] | None:
    by_id = {d.id: d for d in docs}
    listing = "\n".join(f"- {d.id}: {d.title} | {d.hours}h | Rs {d.cost_inr:.0f} | tags {', '.join(d.tags)} | {d.text}" for d in docs)
    prompt = (
        f"Plan {n_days} days in {docs[0].city} for these preferences: {state.preferences.model_dump_json()}.\n"
        f"At most {hours} hours of activities per day; first and last day half of that. "
        f"Rainy days (prefer indoor places): {[i + 1 for i, r in enumerate(rainy) if r]}.\n"
        "Use only these places, each at most once, referring to them by id:\n" + listing
    )
    picks = llm.generate_json(prompt, list[_DayPick], system="You are an expert Indian travel planner.")
    if not picks:
        return None
    plan: list[list[Doc]] = [[] for _ in range(n_days)]
    seen = set()
    for p in picks:
        if 1 <= p.day <= n_days:
            for i in p.doc_ids:
                if i in by_id and i not in seen:
                    plan[p.day - 1].append(by_id[i])
                    seen.add(i)
    return plan if any(plan) else None


def run(state: TripState) -> AgentResult:
    req, prefs = state.request, state.preferences
    city = find_city(req.destination)
    if city is None:
        return AgentResult(agent=NAME, status=Status.ERROR, errors=[f"No destination guide for {req.destination}"])

    retriever = get_retriever()
    query = " ".join(prefs.interests or ["sightseeing", "history", "food"]) + f" things to do in {city}"
    docs = [d for d in retriever.search(city, query, k=12) if not (set(d.tags) & set(prefs.avoid))]
    errors = [retriever.last_error] if getattr(retriever, "last_error", None) else []

    n_days = (req.end_date - req.start_date).days + 1
    dates = [req.start_date + timedelta(days=i) for i in range(n_days)]
    wet = rainy_days(state)
    rainy = [d in wet for d in dates]
    hours = HOURS_PER_DAY.get(prefs.pace, 8)

    plan = llm_plan(docs, n_days, hours, rainy, state) if docs else None
    planner = "gemini" if plan else "greedy"
    if plan is None:
        plan = greedy_plan(docs, n_days, hours, rainy)

    days = []
    for i, picked in enumerate(plan):
        acts = [f"{d.title} ({d.hours:g}h, Rs {d.cost_inr:.0f})" for d in picked]
        if not acts:
            acts = ["Arrival and check-in, explore nearby" if i == 0 else "Free time to explore at your own pace"]
        if rainy[i]:
            acts.append("Rain expected: carry an umbrella")
        days.append(DayPlan(day=i + 1, date=dates[i], activities=acts,
                            est_cost_inr=sum(d.cost_inr for d in picked), sources=[d.id for d in picked]))
    return AgentResult(agent=NAME, status=Status.PARTIAL if errors else Status.OK, data=days, errors=errors,
                       is_mock=False)
