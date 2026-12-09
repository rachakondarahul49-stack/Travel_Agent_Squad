"""Travel Tutor eval suite.

    python -m evals                 # offline (rules, local retriever) + Gemini if GEMINI_API_KEY is set
    python -m evals --offline       # force offline even if a key is set
    python -m evals --no-judge      # skip the LLM-as-judge (saves Gemini calls)

Writes evals/reports/<mode>.json, .md and .html (mode = offline or gemini).
Labelled data lives in evals/data/*.jsonl; see evals/README.md.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import platform
import statistics
import sys
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from travel_agents import llm

HERE = Path(__file__).parent
DATA = HERE / "data"
REPORTS = HERE / "reports"
# Labels like "tomorrow" or "Dec 24" are relative to this date, so the parser is
# always given it as "today". Change it only together with the labels.
TODAY = date(2026, 12, 9)

PRICE_IN = float(os.getenv("EVAL_PRICE_INPUT_PER_M", "0.30"))   # USD per 1M input tokens
PRICE_OUT = float(os.getenv("EVAL_PRICE_OUTPUT_PER_M", "2.50"))  # USD per 1M output tokens (incl. thinking)


def load(name: str) -> list[dict]:
    return [json.loads(line) for line in (DATA / name).read_text(encoding="utf-8").splitlines() if line.strip()]


@contextlib.contextmanager
def offline_env():
    """Hide the Gemini key and database and stop live HTTP, like the test suite does."""
    import travel_agents.agents.weather as weather
    import travel_agents.util as util

    saved = {k: os.environ.pop(k) for k in ("GEMINI_API_KEY", "DATABASE_URL") if k in os.environ}
    old = (util.http_get_json, weather.http_get_json)
    util.http_get_json = weather.http_get_json = lambda *a, **k: None
    try:
        yield
    finally:
        os.environ.update(saved)
        util.http_get_json, weather.http_get_json = old


RETRIES = {"count": 0}


def install_rate_limit(rpm: float, retries: int = 2) -> None:
    """Space out Gemini calls and retry failed ones (429 quota errors on the free tier),
    so the eval measures the model, not the rate limit. Retries are counted in the report."""
    import functools
    import threading

    lock, last = threading.Lock(), [0.0]
    gap = 60.0 / rpm if rpm > 0 else 0.0

    def wrap(fn):
        @functools.wraps(fn)
        def inner(*a, **k):
            for attempt in range(retries + 1):
                with lock:
                    wait = last[0] + gap - time.monotonic()
                    if wait > 0:
                        time.sleep(wait)
                    last[0] = time.monotonic()
                before = llm.USAGE["failures"]
                out = fn(*a, **k)
                if out is not None or llm.USAGE["failures"] == before or not llm.has_key():
                    return out
                if attempt < retries:
                    RETRIES["count"] += 1
                    time.sleep(10 * (attempt + 1))
            return out
        return inner

    llm.generate, llm.generate_json = wrap(llm.generate), wrap(llm.generate_json)


def usage_cost(u: dict) -> float:
    return u["input_tokens"] / 1e6 * PRICE_IN + u["output_tokens"] / 1e6 * PRICE_OUT


# --------------------------------------------------------------------------
# Component evals
# --------------------------------------------------------------------------
def eval_parser(cases):
    from evals.checks import score_parse, summarize_parse
    from travel_agents.parser import parse_message

    rows = []
    for c in cases:
        req, missing, parsed = parse_message(c["message"], today=TODAY)
        rows.append(score_parse(c, req, missing, parsed))
    return summarize_parse(rows)


def eval_prefs(cases):
    from datetime import timedelta

    from evals.checks import score_prefs, summarize_prefs
    from travel_agents.agents import preferences
    from travel_agents.contracts import TripRequest, TripState

    rows, fallbacks = [], 0
    for c in cases:
        req = TripRequest(origin="Hyderabad", destination="Goa", start_date=TODAY + timedelta(days=30),
                          end_date=TODAY + timedelta(days=32), raw_message=c["message"])
        res = preferences.run(TripState(request=req))
        fallbacks += bool(res.errors)
        rows.append(score_prefs(c, res.data))
    out = summarize_prefs(rows)
    out["fell_back_to_keywords"] = fallbacks
    return out


def eval_retrieval(cases, retriever, k=3):
    from evals.checks import score_retrieval, summarize_retrieval

    rows = [score_retrieval(c, [d.id for d in retriever.search(c["city"], c["query"], k=8)], k) for c in cases]
    out = summarize_retrieval(rows, k)
    out["retriever"] = retriever.name
    return out


def tag_queries():
    """The queries the itinerary agent really sends: interest tags + city.
    Easy for the keyword retriever because it scores tags directly."""
    from evals.checks import DOCS

    cases = []
    for city in sorted({d.city for d in DOCS.values()}):
        for tag in sorted({t for d in DOCS.values() if d.city == city for t in d.tags}):
            rel = [d.id for d in DOCS.values() if d.city == city and tag in d.tags]
            cases.append({"id": f"{city}-{tag}", "city": city, "query": f"{tag} things to do in {city}", "relevant": rel})
    return cases


# --------------------------------------------------------------------------
# End to end
# --------------------------------------------------------------------------
def eval_e2e(cases, use_judge: bool):
    from evals import checks as C
    from evals.judge import judge_trip
    from langgraph.checkpoint.memory import InMemorySaver
    from travel_agents.contracts import AgentResult, Preferences, TripRequest, TripState
    from travel_agents.graph import get_app, make_serde, summary_text
    from travel_agents.parser import parse_message
    from travel_agents.service import decide, plan

    app = get_app(InMemorySaver(serde=make_serde()))
    rows = []
    for c in cases:
        row = {"id": c["id"], "tags": c.get("tags", []), "input": c.get("message") or c["request"], "checks": {}}
        llm.reset_usage()
        t0 = time.perf_counter()
        if "message" in c:
            req, missing, _ = parse_message(c["message"], today=TODAY)
        else:
            req, missing = TripRequest(**c["request"]), []
        if req is None:
            row["checks"]["parse.plannable"] = (False, f"asked for {missing}")
            row.update(latency_s=round(time.perf_counter() - t0, 3), usage=llm.reset_usage(), passed=False)
            rows.append(row)
            continue
        if exp := c.get("expect"):
            n_days = (req.end_date - req.start_date).days + 1
            got = {"origin": req.origin, "destination": req.destination, "start_date": req.start_date.isoformat(),
                   "days": n_days, "travelers": req.travelers, "budget_inr": req.budget_inr and round(req.budget_inr)}
            wrong = {k: f"{got[k]} (want {exp[k]})" for k in got if got[k] != exp[k]}
            row["checks"]["parse.matches_label"] = (not wrong, "ok" if not wrong else str(wrong))
        thread = f"eval-{c['id']}-{uuid.uuid4().hex[:6]}"
        try:
            out = plan(app, thread, req)
        except Exception as exc:  # the graph itself crashed
            row["checks"]["graph.no_crash"] = (False, repr(exc))
            row.update(latency_s=round(time.perf_counter() - t0, 3), usage=llm.reset_usage(), passed=False)
            rows.append(row)
            continue
        row["latency_s"] = round(time.perf_counter() - t0, 3)
        values = app.get_state({"configurable": {"thread_id": thread}}).values
        trip = TripState(request=values["request"], preferences=values.get("preferences") or Preferences(),
                         results={k: AgentResult.model_validate(v) for k, v in values.get("results", {}).items()})
        errs = C.agent_errors(trip)
        row["agent_status"] = {k: v["status"] for k, v in out["results"].items()}
        row["mock_agents"] = sorted(k for k, v in out["results"].items() if v.get("is_mock"))
        row["planner"] = "gemini" if llm.USAGE["calls"] else "rules"

        if c.get("expect_blocked"):
            row["checks"]["graph.no_crash"] = (True, "ok")
            row["checks"]["errors_shown_to_user"] = (bool(errs) and "Could not complete" in summary_text(trip),
                                                     "; ".join(errs) or "no agent reported a problem")
            row["checks"]["approval_blocked_for_broken_plan"] = (
                out["status"] != "AWAITING_APPROVAL", f"status {out['status']}: user can still approve and 'book' this plan")
        else:
            row["checks"]["graph.reaches_approval"] = (out["status"] == "AWAITING_APPROVAL", out["status"])
            row["checks"]["graph.no_agent_errors"] = (not errs, "; ".join(errs) or "ok")
            if exp:
                row["checks"]["preferences.mode_matches_label"] = (
                    trip.preferences.travel_mode == exp["travel_mode"], f"{trip.preferences.travel_mode} (want {exp['travel_mode']})")
            row["checks"]["transport.honours_requested_mode"] = C.check_requested_mode(trip)
            row["checks"]["transport.pick_not_dominated"] = C.check_not_dominated(trip)
            row["checks"]["transport.pick_bookable_now"] = C.check_bookable_now(trip)
            row["checks"].update(C.itinerary_checks(trip))
            row["checks"].update(C.budget_checks(trip))
            row["checks"].update(C.weather_checks(trip))
            row["checks"]["respond.amounts_kept_verbatim"] = C.numbers_preserved(summary_text(trip), out["answer"])

            if use_judge and llm.has_key():
                days = [d.model_dump(mode="json") for d in trip.data("itinerary") or []]
                alerts = [a.message for a in trip.data("weather") or []]
                v = judge_trip(trip.request.raw_message, trip.preferences.model_dump(), days, alerts,
                               summary_text(trip), out["answer"])
                row["judge"] = v.model_dump() if v else None

            top = (trip.data("transport") or [None])[0]
            hotel = (trip.data("hotels") or [None])[0]
            booked = decide(app, thread, approved=True).get("booking") or {}
            ok = bool(top) and booked.get("mode") == top.mode and top.service_no in (booked.get("travel") or "") \
                and booked.get("hotel") == (hotel.name if hotel else None)
            row["checks"]["booking.matches_approved_plan"] = (ok, f"booked {booked.get('travel')} + {booked.get('hotel')}")
        row["usage"] = llm.reset_usage()
        row["checks"] = {k: {"ok": v[0], "detail": v[1]} for k, v in row["checks"].items()}
        row["passed"] = all(v["ok"] is not False for v in row["checks"].values())
        rows.append(row)
    return summarize_e2e(rows)


def summarize_e2e(rows):
    from evals.checks import pct

    names = sorted({k for r in rows for k in r["checks"]})
    per_check = {}
    for n in names:
        vals = [r["checks"][n]["ok"] for r in rows if n in r["checks"] and r["checks"][n]["ok"] is not None]
        per_check[n] = {"pass_rate": pct(sum(vals), len(vals)), "passed": sum(vals), "n": len(vals),
                        "failed_cases": [r["id"] for r in rows if n in r["checks"] and r["checks"][n]["ok"] is False]}
    applicable = [v["ok"] for r in rows for v in r["checks"].values() if v["ok"] is not None]
    lat = sorted(r["latency_s"] for r in rows)
    judged = [r["judge"] for r in rows if r.get("judge")]
    calls = [r["usage"]["calls"] for r in rows]
    tokens_in = [r["usage"]["input_tokens"] for r in rows]
    tokens_out = [r["usage"]["output_tokens"] for r in rows]
    cost = [usage_cost(r["usage"]) for r in rows]
    out = {
        "n": len(rows),
        "trips_fully_passing": pct(sum(r["passed"] for r in rows), len(rows)),
        "checks_passing": pct(sum(applicable), len(applicable)),
        "checks_total": len(applicable),
        "per_check": per_check,
        "latency_s": {"p50": round(statistics.median(lat), 3), "p95": round(lat[min(len(lat) - 1, int(0.95 * len(lat)))], 3),
                      "max": round(lat[-1], 3)} if lat else {},
        "llm_per_trip": {"calls": round(statistics.mean(calls), 1), "failed_calls": sum(r["usage"]["failures"] for r in rows),
                         "input_tokens": round(statistics.mean(tokens_in)), "output_tokens": round(statistics.mean(tokens_out)),
                         "cost_usd": round(statistics.mean(cost), 5)},
        "rows": rows,
    }
    if judged:
        out["judge"] = {
            "n": len(judged),
            "relevance_avg": round(statistics.mean(j["relevance"] for j in judged), 2),
            "feasibility_avg": round(statistics.mean(j["feasibility"] for j in judged), 2),
            "reply_faithful": pct(sum(j["reply_faithful"] for j in judged), len(judged)),
            "low_scores": [{"id": r["id"], **r["judge"]} for r in rows if r.get("judge")
                           and min(r["judge"]["relevance"], r["judge"]["feasibility"]) <= 3],
        }
    return out


# --------------------------------------------------------------------------
def run(mode: str, use_judge: bool) -> dict:
    from evals.judge import judge_controls
    from travel_agents.rag import LocalRetriever, get_retriever

    parser_cases, pref_cases = load("parser.jsonl"), load("preferences.jsonl")
    ret_cases, trip_cases = load("retrieval.jsonl"), load("trips.jsonl")
    report = {
        "mode": mode, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": llm.model_name() if mode == "gemini" else None, "python": platform.python_version(),
        "label_today": TODAY.isoformat(), "price_per_m_tokens_usd": {"input": PRICE_IN, "output": PRICE_OUT},
        "dataset_sizes": {"parser": len(parser_cases), "preferences": len(pref_cases), "retrieval": len(ret_cases),
                          "trips": len(trip_cases)},
    }
    t0 = time.perf_counter()
    print(f"[{mode}] parser ...", flush=True)
    report["parser_rules"] = _offline(eval_parser, parser_cases)
    report["preferences_rules"] = _offline(eval_prefs, pref_cases)
    print(f"[{mode}] retrieval ...", flush=True)
    report["retrieval_local"] = eval_retrieval(ret_cases, LocalRetriever())
    report["retrieval_local_tag_queries"] = eval_retrieval(tag_queries(), LocalRetriever())
    if mode == "gemini":
        print("[gemini] parser + preferences with Gemini ...", flush=True)
        report["parser_gemini"] = eval_parser(parser_cases)
        report["preferences_gemini"] = eval_prefs(pref_cases)
        r = get_retriever()
        if r.name == "pgvector":
            report["retrieval_pgvector"] = eval_retrieval(ret_cases, r)
            report["retrieval_pgvector_tag_queries"] = eval_retrieval(tag_queries(), r)
    print(f"[{mode}] end-to-end trips ...", flush=True)
    report["e2e_offline"] = _offline(eval_e2e, trip_cases, False)
    if mode == "gemini":
        report["e2e_gemini"] = eval_e2e(trip_cases, use_judge)
        if use_judge:
            report["judge_controls"] = judge_controls()
    report["runtime_s"] = round(time.perf_counter() - t0, 1)
    report["gemini_retries"] = RETRIES["count"]
    return report


def _offline(fn, *args):
    with offline_env():
        return fn(*args)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="ignore GEMINI_API_KEY / DATABASE_URL")
    ap.add_argument("--no-judge", action="store_true", help="skip the Gemini LLM-as-judge")
    ap.add_argument("--rpm", type=float, default=0, help="max Gemini calls per minute (e.g. 10 on the free tier); 0 = no limit")
    args = ap.parse_args(argv)
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass
    logging.basicConfig(level=logging.ERROR)
    mode = "gemini" if llm.has_key() and not args.offline else "offline"
    if mode == "gemini":
        install_rate_limit(args.rpm)
    report = run(mode, not args.no_judge)

    from evals.report import to_html, to_markdown

    REPORTS.mkdir(exist_ok=True)
    (REPORTS / f"{mode}.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    (REPORTS / f"{mode}.md").write_text(to_markdown(report), encoding="utf-8")
    (REPORTS / f"{mode}.html").write_text(to_html(report), encoding="utf-8")
    e2e = report.get("e2e_gemini") or report["e2e_offline"]
    print(f"\nDone in {report['runtime_s']}s. Trips fully passing: {e2e['trips_fully_passing']}% | "
          f"checks passing: {e2e['checks_passing']}%")
    print(f"Report: {REPORTS / (mode + '.md')}  and  {REPORTS / (mode + '.html')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
