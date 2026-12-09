"""The eval suite itself must keep running (offline, and with a stand-in for Gemini)."""
import json

import pytest

from evals import checks
from evals.report import to_html, to_markdown
from evals.run import load, run


def test_datasets_are_well_formed():
    for case in load("parser.jsonl"):
        assert ("expect" in case) != ("expect_missing" in case), case["id"]
    for case in load("preferences.jsonl"):
        assert set(case["expect"]) == {"food", "hotel_class", "pace", "interests", "avoid", "travel_mode", "nonstop_only"}
    for case in load("retrieval.jsonl"):
        assert case["relevant"] and all(checks.DOCS[d].city == case["city"] for d in case["relevant"]), case["id"]
    ids = [c["id"] for c in load("trips.jsonl")]
    assert len(ids) == len(set(ids))


def test_offline_run_produces_report():
    rep = run("offline", use_judge=False)
    json.dumps(rep, default=str)
    e2e = rep["e2e_offline"]
    assert e2e["n"] == len(load("trips.jsonl"))
    # Things the system is built to guarantee: these must never regress.
    for name in ("itinerary.grounded_in_kb", "budget.parts_add_up", "budget.matches_recomputed_total",
                 "booking.matches_approved_plan", "graph.no_crash"):
        assert e2e["per_check"][name]["pass_rate"] == 100.0, name
    md, page = to_markdown(rep), to_html(rep)
    assert "Offline run" in md and "What is simulated" in md
    assert page.startswith("<!DOCTYPE html>") and "Trips passing every check" in page


def test_gemini_mode_with_fake_model(monkeypatch):
    """No real key in tests: a fake model exercises the Gemini-only paths (judge, verbatim check, report)."""
    from evals.judge import Verdict
    from travel_agents import llm

    monkeypatch.setenv("GEMINI_API_KEY", "fake")

    def fake_json(prompt, schema, system=None, max_output_tokens=2000):
        llm.USAGE["calls"] += 1
        llm.USAGE["input_tokens"] += 100
        return Verdict(relevance=4, feasibility=3, reply_faithful=True, issues=["fake"]) if schema is Verdict else None

    def fake_text(prompt, system=None, max_output_tokens=800):
        llm.USAGE["calls"] += 1
        return "Hi! " + prompt.split("\n\n", 1)[1].replace("Rs 9", "Rs 8")  # drops some amounts on purpose

    monkeypatch.setattr(llm, "generate_json", fake_json)
    monkeypatch.setattr(llm, "generate", fake_text)
    rep = run("gemini", use_judge=True)
    e = rep["e2e_gemini"]
    assert e["judge"]["n"] == 15 and e["judge"]["relevance_avg"] == 4
    assert e["per_check"]["respond.amounts_kept_verbatim"]["n"] == 15
    assert e["llm_per_trip"]["calls"] > 0 and len(rep["judge_controls"]) == 3
    md = to_markdown(rep)
    assert "With Gemini" in md and "Can the judge be trusted" in md


@pytest.mark.parametrize("summary,answer,ok", [
    ("Total Rs 12,000 and Rs 500", "It costs ₹12,000 plus Rs 500", True),
    ("Total Rs 12,000", "It costs about 12k", False),
    ("same", "same", None),
])
def test_numbers_preserved(summary, answer, ok):
    assert checks.numbers_preserved(summary, answer)[0] is ok
