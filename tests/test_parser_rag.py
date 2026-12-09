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


def test_knowledge_base_complete():
    for city, info in CITIES.items():
        assert {"lat", "lon", "airport", "state", "areas", "attractions", "food", "safety"} <= set(info), city
        assert len(info["attractions"]) >= 5
    assert len({d.id for d in all_docs()}) == len(all_docs())


def test_local_retriever_ranks_by_interest():
    docs = LocalRetriever().search("Goa", "beach things to do", k=3)
    assert all(d.city == "Goa" for d in docs) and "beach" in docs[0].tags
