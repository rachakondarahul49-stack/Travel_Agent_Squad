from datetime import date

from travel_agents.data.destinations import CITIES
from travel_agents.parser import parse_message, parse_rules
from travel_agents.rag import LocalRetriever, all_docs

TODAY = date(2026, 12, 9)


def test_parse_full_message():
    p = parse_rules("Plan a trip from Hyderabad to Goa on 10 Jan for 3 days, 2 people, budget 40k", TODAY)
    assert (p.origin, p.destination, p.start_date, p.end_date, p.travelers, p.budget_inr) == \
        ("Hyderabad", "Goa", date(2027, 1, 10), date(2027, 1, 12), 2, 40000)


def test_parse_aliases_iso_dates_and_lakh():
    p = parse_rules("I want to go to Cochin from Bangalore 2027-02-01 to 2027-02-04 solo, budget 1.5 lakh", TODAY)
    assert (p.origin, p.destination, p.start_date, p.end_date, p.travelers, p.budget_inr) == \
        ("Bengaluru", "Kochi", date(2027, 2, 1), date(2027, 2, 4), 1, 150000)


def test_parse_month_first_with_year():
    p = parse_rules("Mumbai Udaipur Feb 5, 2027 to Feb 8, 2027", TODAY)
    assert (p.origin, p.destination, p.start_date, p.end_date) == ("Mumbai", "Udaipur", date(2027, 2, 5), date(2027, 2, 8))


def test_parse_reports_missing_and_merges_followup():
    req, missing, partial = parse_message("trip to Varanasi with 3 friends", TODAY)
    assert req is None and set(missing) == {"origin", "start_date"}
    req, missing, _ = parse_message("from Delhi on 5 March", TODAY, known=partial)
    assert missing == [] and req.origin == "Delhi" and req.destination == "Varanasi" and req.travelers == 3


def test_length_in_days_wins_over_end_date():
    req, _, _ = parse_message("Bengaluru to Jaipur on 14 Mar for 4 days, family of 4", TODAY)
    assert (req.start_date, req.end_date) == (date(2027, 3, 14), date(2027, 3, 17))


def test_change_to_existing_trip_keeps_everything_else():
    _, _, plan = parse_message("Bengaluru to Jaipur on 14 Mar for 5 days, family of 4, budget 90k", TODAY)
    req, missing, _ = parse_message("change it to 3 days", TODAY, known=plan)
    assert missing == [] and (req.origin, req.destination, req.travelers, req.budget_inr) == ("Bengaluru", "Jaipur", 4, 90000)
    assert (req.start_date, req.end_date) == (date(2027, 3, 14), date(2027, 3, 16))
    moved, _, _ = parse_message("move it to 20 Mar", TODAY, known=plan)  # keeps the 5-day length
    assert (moved.start_date, moved.end_date) == (date(2027, 3, 20), date(2027, 3, 24))
    fewer, _, _ = parse_message("make it 2 people", TODAY, known=plan)
    assert fewer.travelers == 2 and fewer.end_date == date(2027, 3, 18)


def test_knowledge_base_complete():
    for city, info in CITIES.items():
        assert {"lat", "lon", "airport", "state", "areas", "attractions", "food", "safety"} <= set(info), city
        assert len(info["attractions"]) >= 5
    assert len({d.id for d in all_docs()}) == len(all_docs())


def test_local_retriever_ranks_by_interest():
    docs = LocalRetriever().search("Goa", "beach things to do", k=3)
    assert all(d.city == "Goa" for d in docs) and "beach" in docs[0].tags


def test_embed_falls_back_when_model_missing(monkeypatch):
    from google.genai import errors

    from travel_agents import rag

    calls = []

    class FakeModels:
        def embed_content(self, model, contents, config):
            calls.append(model)
            if model == "gemini-embedding-2":
                raise errors.ClientError(404, {"error": {"code": 404, "message": "not found", "status": "NOT_FOUND"}})
            assert config.output_dimensionality == 768
            return type("R", (), {"embeddings": [type("E", (), {"values": [0.1] * 768})() for _ in contents]})()

    monkeypatch.setattr("google.genai.Client", lambda *a, **k: type("C", (), {"models": FakeModels()})())
    monkeypatch.delenv("GEMINI_EMBED_MODEL", raising=False)
    vectors = rag.embed(["a"] * 60, "RETRIEVAL_DOCUMENT")
    assert len(vectors) == 60 and calls[0] == "gemini-embedding-2" and calls[-1] == "gemini-embedding-001"


def test_embed_model_from_env_goes_first(monkeypatch):
    from travel_agents import rag

    monkeypatch.setenv("GEMINI_EMBED_MODEL", "my-model")
    assert rag.embed_models()[0] == "my-model"
