import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("gradio")
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="module")
def client():
    import app

    return TestClient(app.app)


def test_plan_and_approve(client):
    trip = {"origin": "Hyderabad", "destination": "Goa", "start_date": "2027-01-10", "end_date": "2027-01-12", "travelers": 2}
    r = client.post("/plan", json={"thread_id": "api-1", "trip": trip})
    assert r.status_code == 200 and r.json()["status"] == "AWAITING_APPROVAL"
    assert client.post("/approve", json={"thread_id": "api-1", "approved": True}).json()["status"] == "BOOKED"
    assert client.post("/approve", json={"thread_id": "api-1", "approved": True}).status_code == 400


def test_chat_endpoint(client):
    r = client.post("/chat", json={"thread_id": "api-2", "message": "Mumbai to Udaipur on 5 Feb for 3 days, couple, budget 50k"})
    assert r.json()["status"] == "AWAITING_APPROVAL" and "Udaipur" in r.json()["answer"]


def test_bad_dates_rejected(client):
    trip = {"origin": "Hyderabad", "destination": "Goa", "start_date": "2027-01-12", "end_date": "2027-01-10"}
    assert client.post("/plan", json={"thread_id": "api-3", "trip": trip}).status_code == 422


def test_ui_loads(client):
    assert client.get("/").status_code == 200
