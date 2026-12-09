"""Scoring functions for the eval suite. Pure functions: data in, numbers out.

Nothing here imports the code it checks for its answers: budget totals,
hour limits and groundedness are recomputed from the knowledge base and the
agents' raw outputs, so a wiring bug in an agent shows up as a failed check.
"""
from __future__ import annotations

import re
from datetime import date
from statistics import mean

from travel_agents.contracts import Preferences, Status, TripState
from travel_agents.data.destinations import CITIES
from travel_agents.rag import all_docs

DOCS = {d.id: d for d in all_docs()}

# The documented rules the budget agent promises to follow (docs/onboarding/budget.md).
FOOD_PER_PERSON_DAY = {"budget": 600, "mid": 1200, "luxury": 2500}
LOCAL_TRANSPORT_PER_DAY = 900
HOURS_PER_DAY = {"relaxed": 6, "moderate": 8, "packed": 10}
OUTDOOR_ONLY = {"beach", "nature", "trek", "views"}
INDOOR_TAGS = {"history", "culture", "temple", "shopping"}


def pct(n: float, d: float) -> float | None:
    return round(100 * n / d, 1) if d else None


# --------------------------------------------------------------------------
# Parser (chat message -> TripRequest)
# --------------------------------------------------------------------------
PARSE_FIELDS = ("origin", "destination", "start_date", "end_date", "travelers", "budget_inr")


def score_parse(case: dict, req, missing: list[str], parsed) -> dict:
    """One parser case. Fields left null in the label are 'not stated, any answer is fine'
    for end_date/travelers, and 'must stay empty' for budget_inr."""
    out = {"id": case["id"], "tags": case.get("tags", []), "message": case["message"]}
    if "expect" in case:
        out["expected_outcome"] = "plan"
        out["outcome_ok"] = req is not None
        fields = {}
        got_src = req if req is not None else parsed
        for f in PARSE_FIELDS:
            gold = case["expect"][f]
            if gold is None and f in ("end_date", "travelers"):
                continue
            got = getattr(got_src, f, None)
            if f == "travelers" and got is None:
                got = 1
            if isinstance(got, date):
                got = got.isoformat()
            if f == "budget_inr" and got is not None:
                got = round(float(got))
            fields[f] = {"gold": gold, "got": got, "ok": got == gold}
        out["fields"] = fields
        out["exact"] = out["outcome_ok"] and all(v["ok"] for v in fields.values())
    else:
        out["expected_outcome"] = "needs_info"
        out["outcome_ok"] = req is None
        invalid = "invalid" in case.get("tags", [])
        out["missing_gold"], out["missing_got"] = case["expect_missing"], missing
        # Invalid requests (past or reversed dates) only need to be refused.
        out["missing_ok"] = out["outcome_ok"] if invalid else set(missing) == set(case["expect_missing"])
        out["exact"] = out["outcome_ok"] and out["missing_ok"]
        if req is not None:
            out["planned_as"] = f"{req.origin} -> {req.destination} {req.start_date}..{req.end_date}"
    return out


def summarize_parse(rows: list[dict]) -> dict:
    plan_rows = [r for r in rows if r["expected_outcome"] == "plan"]
    info_rows = [r for r in rows if r["expected_outcome"] == "needs_info"]
    per_field = {}
    for f in PARSE_FIELDS:
        vals = [r["fields"][f]["ok"] for r in plan_rows if f in r["fields"]]
        per_field[f] = {"accuracy": pct(sum(vals), len(vals)), "n": len(vals)}
    all_fields = [v["ok"] for r in plan_rows for v in r["fields"].values()]
    return {
        "n": len(rows),
        "exact_match": pct(sum(r["exact"] for r in rows), len(rows)),
        "outcome_accuracy": pct(sum(r["outcome_ok"] for r in rows), len(rows)),
        "plannable_parsed": pct(sum(r["outcome_ok"] for r in plan_rows), len(plan_rows)),
        "incomplete_or_invalid_caught": pct(sum(r["outcome_ok"] for r in info_rows), len(info_rows)),
        "right_follow_up_question": pct(sum(r["missing_ok"] for r in info_rows), len(info_rows)),
        "field_accuracy": pct(sum(all_fields), len(all_fields)),
        "per_field": per_field,
        "failures": [r for r in rows if not r["exact"]],
    }


# --------------------------------------------------------------------------
# Preferences
# --------------------------------------------------------------------------
PREF_SCALARS = ("food", "hotel_class", "pace", "travel_mode", "nonstop_only")


def score_prefs(case: dict, p: Preferences) -> dict:
    gold = case["expect"]
    out = {"id": case["id"], "tags": case.get("tags", []), "message": case["message"], "fields": {}}
    for f in PREF_SCALARS:
        got = getattr(p, f)
        out["fields"][f] = {"gold": gold[f], "got": got, "ok": got == gold[f]}
    for f in ("interests", "avoid"):
        g, s = set(gold[f]), set(getattr(p, f))
        out["fields"][f] = {"gold": sorted(g), "got": sorted(s), "ok": g == s,
                            "tp": len(g & s), "fp": len(s - g), "fn": len(g - s)}
    out["exact"] = all(v["ok"] for v in out["fields"].values())
    return out


def _f1(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(100 * p, 1), "recall": round(100 * r, 1), "f1": round(100 * f, 1)}


def summarize_prefs(rows: list[dict]) -> dict:
    out = {"n": len(rows), "exact_match": pct(sum(r["exact"] for r in rows), len(rows)), "per_field": {}}
    for f in PREF_SCALARS:
        out["per_field"][f] = {"accuracy": pct(sum(r["fields"][f]["ok"] for r in rows), len(rows))}
    for f in ("interests", "avoid"):
        tp, fp, fn = (sum(r["fields"][f][k] for r in rows) for k in ("tp", "fp", "fn"))
        out["per_field"][f] = {"accuracy": pct(sum(r["fields"][f]["ok"] for r in rows), len(rows)), **_f1(tp, fp, fn)}
    negs = [r for r in rows if "negation" in r["tags"]]
    out["negation_cases_exact"] = pct(sum(r["exact"] for r in negs), len(negs))
    out["failures"] = [r for r in rows if not r["exact"]]
    return out


# --------------------------------------------------------------------------
# Retrieval
# --------------------------------------------------------------------------
def score_retrieval(case: dict, got_ids: list[str], k: int = 3) -> dict:
    rel = set(case["relevant"])
    rank = next((i + 1 for i, d in enumerate(got_ids) if d in rel), None)
    top = got_ids[:k]
    return {"id": case["id"], "city": case["city"], "query": case["query"], "relevant": sorted(rel), "got": got_ids[:5],
            "hit@1": bool(got_ids[:1] and got_ids[0] in rel), f"hit@{k}": bool(rel & set(top)),
            f"recall@{k}": len(rel & set(top)) / len(rel), f"precision@{k}": len(rel & set(top)) / k,
            "rr": 1 / rank if rank else 0.0, "first_relevant_rank": rank}


def summarize_retrieval(rows: list[dict], k: int = 3) -> dict:
    n = len(rows)
    return {"n": n,
            "hit@1": pct(sum(r["hit@1"] for r in rows), n),
            f"hit@{k}": pct(sum(r[f"hit@{k}"] for r in rows), n),
            f"recall@{k}": round(100 * mean(r[f"recall@{k}"] for r in rows), 1) if n else None,
            f"precision@{k}": round(100 * mean(r[f"precision@{k}"] for r in rows), 1) if n else None,
            "mrr": round(mean(r["rr"] for r in rows), 3) if n else None,
            "failures": [r for r in rows if not r["hit@1"]]}


# --------------------------------------------------------------------------
# End-to-end trip checks. Each returns (passed: bool | None, detail). None = not applicable.
# --------------------------------------------------------------------------
def _top(trip: TripState):
    t = trip.data("transport")
    return t[0] if t else None


def check_requested_mode(trip: TripState):
    want = trip.preferences.travel_mode
    if want == "any":
        return None, "no mode requested"
    top = _top(trip)
    if top is None:
        return False, "no transport options"
    if top.mode == want:
        return True, f"asked {want}, got {top.mode}"
    r = trip.results.get("transport")
    told = any(want in e for e in (r.errors if r else []))
    return told, f"asked {want}, got {top.mode}" + (" (user told none exist)" if told else " without explanation")


def _odd_hours(o) -> bool:
    dep, arr = int(o.depart[11:13]), int(o.arrive[11:13])
    return (o.mode == "flight" and (dep < 6 or dep >= 22)) or arr < 5


def _less_convenient(o, top) -> bool:
    """A cheaper, faster option is still a fair 'no' if it is less comfortable or at worse hours."""
    berth = lambda x: x.mode == "train" and not x.travel_class.startswith(("CC", "EC")) or "berth" in x.travel_class  # noqa: E731
    non_ac = lambda x: x.service_name.startswith("Non-AC") or x.travel_class.startswith("SL")  # noqa: E731
    return (berth(top) and not berth(o)) or (non_ac(o) and not non_ac(top)) or (_odd_hours(o) and not _odd_hours(top))


def check_not_dominated(trip: TripState):
    """Fails when another option is cheaper AND faster door to door AND bookable AND no less comfortable."""
    opts = trip.data("transport") or []
    if not opts:
        return None, "no options"
    top = opts[0]
    if trip.preferences.travel_mode != "any":
        opts = [o for o in opts if o.mode == top.mode]  # the user restricted the mode
    better = [o for o in opts[1:] if o.price_inr < top.price_inr and o.door_to_door_min < top.door_to_door_min
              and o.availability.startswith("AVAILABLE") and not _less_convenient(o, top)]
    if better:
        b = better[0]
        return False, (f"pick {top.mode} {top.service_no} Rs {top.price_inr:,.0f}/{top.door_to_door_min} min is beaten by "
                       f"{b.mode} {b.service_no} Rs {b.price_inr:,.0f}/{b.door_to_door_min} min")
    return True, f"{top.mode} {top.service_no}"


def check_bookable_now(trip: TripState):
    """The pick must be bookable today: no waitlist, no RAC, no 'booking opens later'. Depends on the run date."""
    top = _top(trip)
    if top is None:
        return None, "no options"
    return top.availability.startswith("AVAILABLE"), f"{top.mode} {top.service_no}: {top.availability}"


def itinerary_checks(trip: TripState) -> dict:
    req, prefs = trip.request, trip.preferences
    days = trip.data("itinerary")
    if not days:
        return {"itinerary.produced": (False, "no itinerary")}
    city = next((c for c in CITIES if c.lower() == req.destination.lower()), req.destination)
    srcs = [s for d in days for s in d.sources]
    out = {"itinerary.produced": (True, f"{len(days)} days")}

    bad = [s for s in srcs if s not in DOCS or DOCS[s].city != city]
    out["itinerary.grounded_in_kb"] = (not bad, f"{len(srcs) - len(bad)}/{len(srcs)} places from the {city} guide"
                                       + (f"; not grounded: {bad}" if bad else ""))

    mism = [s for d in days for s in d.sources if s in DOCS and not any(a.startswith(DOCS[s].title) for a in d.activities)]
    out["itinerary.text_matches_sources"] = (not mism, "ok" if not mism else f"sources not shown: {mism}")

    dup = sorted({s for s in srcs if srcs.count(s) > 1})
    out["itinerary.no_repeats"] = (not dup, "ok" if not dup else f"repeated {dup}")

    limit = HOURS_PER_DAY.get(prefs.pace, 8)
    over = []
    for i, d in enumerate(days):
        cap = limit / 2 if len(days) > 1 and i in (0, len(days) - 1) else limit
        h = sum(DOCS[s].hours for s in d.sources if s in DOCS)
        if h > cap:
            over.append(f"day {d.day}: {h:g}h > {cap:g}h")
    out["itinerary.fits_pace_hours"] = (not over, "ok" if not over else "; ".join(over))

    hit = [s for s in srcs if s in DOCS and set(DOCS[s].tags) & set(prefs.avoid)]
    out["itinerary.respects_avoid"] = (None, "nothing to avoid") if not prefs.avoid else (
        not hit, "ok" if not hit else f"includes avoided {hit}")

    city_tags = {t for d in DOCS.values() if d.city == city for t in d.tags}
    wanted = [i for i in prefs.interests if i in city_tags]
    covered = {t for s in srcs if s in DOCS for t in DOCS[s].tags}
    miss = [i for i in wanted if i not in covered]
    out["itinerary.covers_interests"] = (None, "no matching interests") if not wanted else (
        not miss, f"{len(wanted) - len(miss)}/{len(wanted)} interests covered" + (f"; missing {miss}" if miss else ""))

    empty = [d.day for d in days if not d.sources]
    out["itinerary.no_empty_days"] = (not empty, "ok" if not empty else f"days with no planned place: {empty}")

    wrong = [d.day for d in days if abs(d.est_cost_inr - sum(DOCS[s].cost_inr for s in d.sources if s in DOCS)) > 0.5]
    out["itinerary.cost_from_sources"] = (not wrong, "ok" if not wrong else f"cost does not match sources on days {wrong}")

    wet = {a.day for a in (trip.data("weather") or []) if a.kind == "weather" and a.severity == "warning" and a.day}
    if wet:
        outdoor = [f"day {d.day}: {DOCS[s].title}" for d in days if d.date in wet for s in d.sources
                   if s in DOCS and set(DOCS[s].tags) & OUTDOOR_ONLY and not set(DOCS[s].tags) & INDOOR_TAGS]
        out["itinerary.rain_aware"] = (not outdoor, "ok" if not outdoor else "outdoor on rainy days: " + "; ".join(outdoor))
    else:
        out["itinerary.rain_aware"] = (None, "no rainy days")
    return out


def expected_budget(trip: TripState) -> float | None:
    """Recompute the total from the raw agent outputs with the documented rules."""
    req, prefs = trip.request, trip.preferences
    top, hotels, days = _top(trip), trip.data("hotels"), trip.data("itinerary")
    n_days = (req.end_date - req.start_date).days + 1
    travel = top.price_inr * 2 * req.travelers if top else 0
    hotel = hotels[0].price_per_night_inr * req.nights * ((req.travelers + 1) // 2) if hotels else 0
    acts = sum(d.est_cost_inr for d in days) * req.travelers if days else 0
    other = FOOD_PER_PERSON_DAY.get(prefs.hotel_class, 1200) * req.travelers * n_days + LOCAL_TRANSPORT_PER_DAY * n_days
    return round(travel + hotel + acts + other, 2)


def budget_checks(trip: TripState) -> dict:
    b = trip.data("budget")
    if b is None:
        return {"budget.produced": (False, "no budget")}
    out = {"budget.produced": (True, f"Rs {b.total_inr:,.0f} ({b.status})")}
    parts = b.flight_inr + b.hotel_inr + b.activities_inr + b.food_transport_inr
    out["budget.parts_add_up"] = (abs(parts - b.total_inr) < 1, f"parts {parts:,.0f} vs total {b.total_inr:,.0f}")
    exp = expected_budget(trip)
    out["budget.matches_recomputed_total"] = (abs(exp - b.total_inr) < 1, f"recomputed {exp:,.0f} vs agent {b.total_inr:,.0f}")
    top = _top(trip)
    out["budget.uses_picked_mode"] = (None, "no transport") if not top else (
        b.transport_mode == top.mode, f"budget counts {b.transport_mode}, plan picks {top.mode}")
    req = trip.request
    if req.budget_inr is None:
        ok = b.status == "NO_BUDGET"
    else:
        ok = (b.status == "OVER_BUDGET") == (b.total_inr > req.budget_inr) and abs(b.difference_inr - abs(req.budget_inr - b.total_inr)) < 1
    out["budget.status_correct"] = (ok, f"{b.status}, difference Rs {b.difference_inr:,.0f}")
    if b.status == "OVER_BUDGET":
        saves = [float(m.replace(",", "")) for s in b.suggestions for m in re.findall(r"saves(?: up to)? Rs ([\d,]+)", s)]
        good = bool(b.suggestions) and all(x > 0 for x in saves)
        enough = sum(saves) >= b.difference_inr
        out["budget.useful_suggestions"] = (good, f"{len(b.suggestions)} tips, total savings Rs {sum(saves):,.0f}")
        out["budget.suggestions_close_gap"] = (enough, f"savings Rs {sum(saves):,.0f} vs over by Rs {b.difference_inr:,.0f}")
    else:
        out["budget.useful_suggestions"] = (None, "within budget")
        out["budget.suggestions_close_gap"] = (None, "within budget")
    return out


def weather_checks(trip: TripState) -> dict:
    alerts = trip.data("weather")
    if alerts is None:
        return {"weather.alerts_complete": (False, "no alerts")}
    kinds = {a.kind for a in alerts}
    need = {"weather", "visa", "safety", "food"}
    out = {"weather.alerts_complete": (need <= kinds, f"kinds {sorted(kinds)}")}
    r = trip.results.get("weather")
    if r and r.is_mock:  # seasonal fallback: we know what it should say
        city = next((c for c in CITIES if c.lower() == trip.request.destination.lower()), None)
        if city:
            req = trip.request
            months = {req.start_date.month, req.end_date.month}
            rainy = bool(months & set(CITIES[city]["rainy_months"]))
            warned = any(a.kind == "weather" and a.severity == "warning" and "rain" in a.message.lower() for a in alerts)
            out["weather.season_matches_climate"] = (rainy == warned, f"rainy season {rainy}, rain warning {warned}")
    return out


NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_preserved(summary: str, answer: str):
    """Every rupee amount in the deterministic summary must appear verbatim in the LLM reply."""
    if summary.strip() == answer.strip():
        return None, "reply is the deterministic summary (no LLM rewrite)"
    amounts = {m for m in re.findall(r"Rs ([\d,]+)", summary)}
    norm = answer.replace("₹", "Rs ").replace("INR", "Rs")
    missing = sorted(a for a in amounts if a not in norm)
    return not missing, f"{len(amounts) - len(missing)}/{len(amounts)} amounts kept" + (f"; missing {missing[:6]}" if missing else "")


def agent_errors(trip: TripState) -> list[str]:
    return [f"{n}: {'; '.join(r.errors) or 'error'}" for n, r in trip.results.items() if r.status == Status.ERROR]
