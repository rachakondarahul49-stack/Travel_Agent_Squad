"""Turn a report dict from evals.run into Markdown (for the repo and the app) and HTML (for the demo)."""
from __future__ import annotations

import html
from typing import Any

SIMULATED = [
    "Flights, trains, buses and hotels are **simulated** (seeded generators built from real distances, brands and fare rules). "
    "Transport checks test the ranking logic, not real availability or real prices.",
    "`transport.pick_bookable_now` depends on the day the suite runs: trains open for booking 60 days ahead, "
    "so a trip months away shows 'Booking opens ...' and fails this check until then.",
    "Weather is live Open-Meteo only for trips within 15 days; every eval trip is further out, so the seasonal fallback is what is tested.",
    "Budget recomputation uses the same documented rules as the budget agent (Rs 1,200 food per person per day for mid class, "
    "Rs 900 local transport per day, round trip = 2 x one-way fare). It catches wiring and arithmetic bugs, not whether those rules are realistic.",
    "Labels were written by one person (the TL with Claude) and have not been double-annotated. Several cases were chosen "
    "*because* they are hard (typos, Hinglish, negation, unsupported cities), so these numbers are not an estimate of the "
    "accuracy on typical user traffic.",
    "Retrieval labels were written against a 66-document knowledge base (10 cities, 6-8 places each). The itinerary agent asks for "
    "k=12, which is more than any city has, so in the app retrieval returns every place in the city and ranking only "
    "matters for the order Gemini sees them in.",
]


def _p(v: Any) -> str:
    return "n/a" if v is None else f"{v}%" if isinstance(v, (int, float)) else str(v)


def _row(*cells) -> str:
    return "| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in cells) + " |"


def _parser_section(rep: dict) -> list[str]:
    cols = [k for k in ("parser_rules", "parser_gemini") if k in rep]
    names = {"parser_rules": "Rules (offline)", "parser_gemini": "Gemini + rules"}
    L = ["## 1. Chat parsing (message -> trip request)", "",
         f"{rep['dataset_sizes']['parser']} labelled messages: clear requests, aliases (Bombay, Madras), relative dates, "
         "missing details, typos, Hinglish, unsupported cities, past and reversed dates. "
         "Field accuracy counts only fields the message states.", "",
         _row("Metric", *[names[c] for c in cols]), _row(*["---"] * (len(cols) + 1))]
    for key, label in [("exact_match", "Whole case right"), ("plannable_parsed", "Complete requests turned into a plan"),
                       ("incomplete_or_invalid_caught", "Incomplete / invalid requests caught"),
                       ("right_follow_up_question", "Asked for the right missing detail"), ("field_accuracy", "Field accuracy")]:
        L.append(_row(label, *[_p(rep[c][key]) for c in cols]))
    for f in ("origin", "destination", "start_date", "end_date", "travelers", "budget_inr"):
        L.append(_row(f"&nbsp;&nbsp;{f}", *[f"{_p(rep[c]['per_field'][f]['accuracy'])} (n={rep[c]['per_field'][f]['n']})" for c in cols]))
    for c in cols:
        L += ["", f"**Failures, {names[c]}** ({len(rep[c]['failures'])}):", ""]
        for r in rep[c]["failures"]:
            if r["expected_outcome"] == "plan":
                wrong = {k: v["got"] for k, v in r["fields"].items() if not v["ok"]}
                what = ("not planned; " if not r["outcome_ok"] else "") + (f"wrong {wrong}" if wrong else "")
            else:
                what = (f"planned it anyway as {r.get('planned_as')}" if not r["outcome_ok"]
                        else f"asked for {r['missing_got']} instead of {r['missing_gold']}")
            L.append(f"- `{r['id']}` [{', '.join(r['tags'])}] \"{r['message']}\": {what}")
    return L


def _prefs_section(rep: dict) -> list[str]:
    cols = [k for k in ("preferences_rules", "preferences_gemini") if k in rep]
    names = {"preferences_rules": "Keywords (offline)", "preferences_gemini": "Gemini"}
    L = ["## 2. Preference extraction", "",
         f"{rep['dataset_sizes']['preferences']} labelled messages, including negation (\"no non-veg\", \"not a fan of shopping\") "
         "and traps (\"allergic to seafood\" is not a beach interest).", "",
         _row("Metric", *[names[c] for c in cols]), _row(*["---"] * (len(cols) + 1))]
    L.append(_row("All fields right", *[_p(rep[c]["exact_match"]) for c in cols]))
    L.append(_row("Negation cases all right", *[_p(rep[c]["negation_cases_exact"]) for c in cols]))
    for f in ("food", "hotel_class", "pace", "travel_mode", "nonstop_only"):
        L.append(_row(f"{f} accuracy", *[_p(rep[c]["per_field"][f]["accuracy"]) for c in cols]))
    for f in ("interests", "avoid"):
        L.append(_row(f"{f} P / R / F1", *[
            f"{rep[c]['per_field'][f]['precision']} / {rep[c]['per_field'][f]['recall']} / {rep[c]['per_field'][f]['f1']}" for c in cols]))
    if "preferences_gemini" in rep:
        L.append(_row("Gemini calls that fell back to keywords", "", rep["preferences_gemini"]["fell_back_to_keywords"]))
    for c in cols:
        L += ["", f"**Failures, {names[c]}** ({len(rep[c]['failures'])}):", ""]
        for r in rep[c]["failures"]:
            wrong = "; ".join(f"{k}: got {v['got']}, want {v['gold']}" for k, v in r["fields"].items() if not v["ok"])
            L.append(f"- `{r['id']}` \"{r['message']}\": {wrong}")
    return L


def _retrieval_section(rep: dict) -> list[str]:
    cols = [k for k in ("retrieval_local", "retrieval_local_tag_queries", "retrieval_pgvector", "retrieval_pgvector_tag_queries") if k in rep]
    names = {"retrieval_local": "Local keyword, natural queries", "retrieval_local_tag_queries": "Local keyword, agent's tag queries",
             "retrieval_pgvector": "pgvector (Gemini embeddings), natural queries",
             "retrieval_pgvector_tag_queries": "pgvector, agent's tag queries"}
    L = ["## 3. RAG retrieval (itinerary knowledge base)", "",
         f"{rep['dataset_sizes']['retrieval']} natural-language questions with hand-labelled relevant places "
         "(\"houseboat on the backwaters\" -> Alleppey Backwater Day Cruise). The agent's own queries are interest tags "
         "(\"beach food things to do in Goa\"); those are listed separately because the keyword retriever scores tags directly, "
         "so that column is close to circular.", "",
         _row("Metric", *[names[c] for c in cols]), _row(*["---"] * (len(cols) + 1))]
    L.append(_row("Queries", *[rep[c]["n"] for c in cols]))
    for key in ("hit@1", "hit@3", "recall@3", "precision@3"):
        L.append(_row(key, *[_p(rep[c][key]) for c in cols]))
    L.append(_row("MRR", *[rep[c]["mrr"] for c in cols]))
    for c in cols:
        if "tag" in c:
            continue
        L += ["", f"**Missed at rank 1, {names[c]}** ({len(rep[c]['failures'])}):", ""]
        for r in rep[c]["failures"]:
            L.append(f"- `{r['id']}` {r['city']}: \"{r['query']}\" -> got {r['got'][:3]}, want {r['relevant']} "
                     f"(first relevant at rank {r['first_relevant_rank']})")
    return L


def _e2e_table(e: dict, title: str) -> list[str]:
    L = [f"### {title}", "",
         f"**{_p(e['trips_fully_passing'])} of {e['n']} trips pass every check; {_p(e['checks_passing'])} of "
         f"{e['checks_total']} individual checks pass.**", "",
         _row("Check", "Pass rate", "Passed / applicable", "Failing trips"), _row("---", "---", "---", "---")]
    for name, v in e["per_check"].items():
        L.append(_row(f"`{name}`", _p(v["pass_rate"]), f"{v['passed']}/{v['n']}", ", ".join(v["failed_cases"]) or ""))
    lat, u = e["latency_s"], e["llm_per_trip"]
    L += ["", f"Latency per trip (plan, without approval): p50 {lat['p50']} s, p95 {lat['p95']} s, max {lat['max']} s. "
          f"Gemini per trip: {u['calls']} calls ({u['failed_calls']} failed in total), {u['input_tokens']:,} input + "
          f"{u['output_tokens']:,} output tokens, about ${u['cost_usd']:.4f}."]
    if j := e.get("judge"):
        L += ["", f"**LLM judge (Gemini) on {j['n']} trips:** relevance {j['relevance_avg']}/5, feasibility "
              f"{j['feasibility_avg']}/5, reply faithful to plan data {_p(j['reply_faithful'])}."]
        for r in j["low_scores"]:
            L.append(f"- `{r['id']}` relevance {r['relevance']}, feasibility {r['feasibility']}: {'; '.join(r['issues'])}")
    L += ["", "<details><summary>Every failed check with details</summary>", ""]
    for r in e["rows"]:
        bad = [(k, v["detail"]) for k, v in r["checks"].items() if v["ok"] is False]
        if bad:
            L.append(f"- `{r['id']}` [{', '.join(r['tags'])}]: " + "; ".join(f"**{k}**: {d}" for k, d in bad))
    L += ["", "</details>"]
    return L


def headline(rep: dict) -> list[tuple[str, str, str]]:
    """(label, value, note) tiles for the top of the report."""
    e = rep.get("e2e_gemini") or rep["e2e_offline"]
    p = rep.get("parser_gemini") or rep["parser_rules"]
    f = rep.get("preferences_gemini") or rep["preferences_rules"]
    r = rep.get("retrieval_pgvector") or rep["retrieval_local"]
    tiles = [
        ("Trips passing every check", _p(e["trips_fully_passing"]), f"{e['n']} end-to-end trips"),
        ("Individual checks passing", _p(e["checks_passing"]), f"{e['checks_total']} checks"),
        ("Chat parsing, whole case right", _p(p["exact_match"]), f"{p['n']} messages"),
        ("Preferences, all fields right", _p(f["exact_match"]), f"{f['n']} messages"),
        ("Retrieval hit@3", _p(r["hit@3"]), f"{r['n']} queries, {r['retriever']}"),
        ("Itinerary places grounded in KB", _p(e["per_check"].get("itinerary.grounded_in_kb", {}).get("pass_rate")), "no invented places"),
    ]
    if j := e.get("judge"):
        tiles.append(("Judge relevance / feasibility", f"{j['relevance_avg']} / {j['feasibility_avg']}", "out of 5"))
    return tiles


def to_markdown(rep: dict) -> str:
    mode = rep["mode"]
    L = [f"# Travel Tutor eval report ({mode})", "",
         f"Generated {rep['generated_at']} · mode **{mode}**" + (f" · model `{rep['model']}`" if rep.get("model") else "")
         + f" · runtime {rep['runtime_s']} s · reproduce with `python -m evals" + (" --offline" if mode == "offline" else "") + "`"
         + (f" · {rep['gemini_retries']} Gemini calls retried after errors" if rep.get("gemini_retries") else ""), ""]
    if mode == "offline":
        L += ["> **Offline run: no Gemini key.** Every agent used its rule-based fallback, so this measures the fallbacks "
              "the app uses when Gemini is down or out of quota. The Gemini columns, the pgvector retriever and the "
              "LLM judge appear only when the suite runs with `GEMINI_API_KEY` (and `DATABASE_URL` for pgvector).", ""]
    L += ["## Headline", "", _row("Metric", "Value", ""), _row("---", "---", "---")]
    L += [_row(a, b, c) for a, b, c in headline(rep)]
    L += ["", "## What is simulated or limited", ""] + [f"- {s}" for s in SIMULATED] + [""]
    L += _parser_section(rep) + [""] + _prefs_section(rep) + [""] + _retrieval_section(rep) + [""]
    L += ["## 4. End-to-end trips", "",
          f"{rep['dataset_sizes']['trips']} chat requests run through the whole LangGraph flow (parse -> 7 agents -> reply -> "
          "approve -> mock booking). Each trip gets up to ~25 code checks: transport pick sanity, itinerary groundedness, "
          "pace and avoid rules, budget arithmetic against an independent recomputation, weather, and whether the booking "
          "matches what was approved. Two trips are deliberately broken (unsupported city, same origin and destination) "
          "to test failure handling. `n/a` checks are skipped, not passed.", ""]
    if "e2e_gemini" in rep:
        L += _e2e_table(rep["e2e_gemini"], "With Gemini (as deployed)") + [""]
    L += _e2e_table(rep["e2e_offline"], "Offline fallbacks (no Gemini)") + [""]
    if ctl := rep.get("judge_controls"):
        ok = sum(1 for c in ctl if c["ok"])
        L += ["## 5. Can the judge be trusted?", "",
              f"The judge graded 3 control plans with known answers and got **{ok}/3** right. "
              "It is the same model family that made the plans, so treat its scores as a second opinion, not ground truth.", "",
              _row("Control", "Expected", "Relevance", "Feasibility", "Judge right?"), _row(*["---"] * 5)]
        for c in ctl:
            L.append(_row(c["control"], c["expected"], c.get("relevance", "-"), c.get("feasibility", "-"),
                          {True: "yes", False: "NO", None: "call failed"}[c["ok"]]))
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------
CSS = """
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1b;--muted:#5f5e5a;--line:#e3e2dc;--good:#1b7f4c;--goodbg:#e6f4ec;
--bad:#b3261e;--badbg:#fbe9e7;--warn:#8a5a00;--warnbg:#fdf3dc}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1d;--ink:#ecebe6;--muted:#a3a29c;--line:#34332f;
--good:#5cc98f;--goodbg:#173325;--bad:#ff8a80;--badbg:#3a1d1a;--warn:#f0c060;--warnbg:#3a2e12}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:1100px;margin:0 auto;padding:28px 20px 60px}h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:34px 0 10px}
h3{font-size:16px;margin:22px 0 8px}.sub{color:var(--muted);margin:0 0 18px}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.tile .v{font-size:28px;font-weight:650;font-variant-numeric:tabular-nums}.tile .l{font-size:13px}.tile .n{color:var(--muted);font-size:12px}
.note{background:var(--warnbg);color:var(--ink);border:1px solid var(--line);border-radius:10px;padding:12px 16px;margin:16px 0}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden;font-size:14px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted);font-weight:600;font-size:13px}
td.num{font-variant-numeric:tabular-nums;white-space:nowrap}.chip{display:inline-block;border-radius:6px;padding:1px 7px;font-size:12.5px;font-weight:600}
.ok{background:var(--goodbg);color:var(--good)}.bad{background:var(--badbg);color:var(--bad)}.mid{background:var(--warnbg);color:var(--warn)}
ul{padding-left:20px}li{margin:3px 0}code{font-size:13px}details{margin-top:8px}summary{cursor:pointer;color:var(--muted)}
"""


def _chip(v) -> str:
    if v is None:
        return '<span class="chip">n/a</span>'
    cls, icon = ("ok", "✓") if v >= 90 else ("mid", "!") if v >= 60 else ("bad", "✗")
    return f'<span class="chip {cls}">{icon} {v}%</span>'


def _md_to_html(md: str) -> str:
    """Tiny converter for the Markdown this module writes (headings, tables, lists, bold, code)."""
    import re

    def inline(s: str) -> str:
        s = html.escape(s, quote=False).replace("&amp;nbsp;", "&nbsp;")
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"(?<!\w)\*([^*]+)\*(?!\w)", r"<i>\1</i>", s)

        def pctcell(m):
            return _chip(float(m.group(1)))
        return s

    out, lines, i = [], md.splitlines(), 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip("|").split(" | ")])
                i += 1
            head, body = rows[0], rows[2:]
            t = ["<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"]
            for r in body:
                cells = []
                for c in r:
                    m = re.fullmatch(r"(\d+(?:\.\d+)?)%", c)
                    cells.append(f'<td class="num">{_chip(float(m.group(1)))}</td>' if m else f"<td>{inline(c)}</td>")
                t.append("<tr>" + "".join(cells) + "</tr>")
            out.append("".join(t) + "</tbody></table>")
            continue
        if ln.startswith("# "):
            out.append(f"<h1>{inline(ln[2:])}</h1>")
        elif ln.startswith("## "):
            out.append(f"<h2>{inline(ln[3:])}</h2>")
        elif ln.startswith("### "):
            out.append(f"<h3>{inline(ln[4:])}</h3>")
        elif ln.startswith("> "):
            out.append(f'<div class="note">{inline(ln[2:])}</div>')
        elif ln.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(f"<li>{inline(lines[i][2:])}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        elif ln.startswith("<details>") or ln.startswith("</details>"):
            out.append(ln)
        elif ln.strip():
            out.append(f"<p>{inline(ln)}</p>")
        i += 1
    return "\n".join(out)


def to_html(rep: dict) -> str:
    md = to_markdown(rep)
    # Replace the headline table with tiles.
    body = md.split("## Headline", 1)
    tiles = "".join(f'<div class="tile"><div class="v">{html.escape(v)}</div><div class="l">{html.escape(l)}</div>'
                    f'<div class="n">{html.escape(n)}</div></div>' for l, v, n in headline(rep))
    rest = body[1].split("## What is simulated", 1)[1]
    page = _md_to_html(body[0]) + f'<h2>Headline</h2><div class="tiles">{tiles}</div>' + _md_to_html("## What is simulated" + rest)
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Travel Tutor evals ({rep['mode']})</title><style>{CSS}</style></head><body><main>{page}</main></body></html>")
