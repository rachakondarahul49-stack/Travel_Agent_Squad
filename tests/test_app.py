import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("gradio")
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="module")
def anon(tmp_path_factory):
    """A browser that is not signed in. Users go to a throwaway SQLite file."""
    import app
    from travel_agents.auth import UserStore

    from travel_agents.userdata import UserData

    path = str(tmp_path_factory.mktemp("users") / "users.sqlite3")
    app.auth.store = UserStore(None, path)
    app.user_data.__init__(None, path)  # in place: the Gradio UI holds the same object
    return TestClient(app.app)


def _signed_in(username: str) -> TestClient:
    import app

    c = TestClient(app.app)
    r = c.post("/signup", data={"username": username, "password": "goa-trip-2027", "confirm": "goa-trip-2027"},
               follow_redirects=False)
    assert r.status_code == 303 and "tt_session=" in r.headers["set-cookie"]
    return c


@pytest.fixture(scope="module")
def client(anon):
    return _signed_in("tester")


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


def test_pick_endpoint(client):
    trip = {"origin": "Hyderabad", "destination": "Goa", "start_date": "2027-01-10", "end_date": "2027-01-12", "travelers": 2}
    options = client.post("/plan", json={"thread_id": "api-4", "trip": trip}).json()["results"]["transport"]["data"]
    bus = next(o for o in options if o["mode"] == "bus")
    r = client.post("/pick", json={"thread_id": "api-4", "service_no": bus["service_no"]})
    assert r.status_code == 200 and r.json()["results"]["budget"]["data"]["transport_mode"] == "bus"
    assert client.post("/pick", json={"thread_id": "api-4", "service_no": "NOPE"}).status_code == 400
    assert client.post("/approve", json={"thread_id": "api-4", "approved": True}).json()["booking"]["mode"] == "bus"


def test_login_required(anon):
    assert anon.get("/", headers={"accept": "text/html"}, follow_redirects=False).headers["location"] == "/login"
    assert anon.get("/docs", headers={"accept": "text/html"}, follow_redirects=False).status_code == 303
    assert anon.post("/chat", json={"thread_id": "x", "message": "hi"}).status_code == 401
    assert anon.get("/config").status_code == 401
    assert anon.get("/login").status_code == 200 and "Sign in" in anon.get("/login").text
    assert anon.get("/healthz").text == "ok"


def test_signup_signin_signout(anon):
    import app

    c = TestClient(app.app)
    assert c.post("/signup", data={"username": "Asha", "password": "short", "confirm": "short"}).status_code == 400
    assert c.post("/signup", data={"username": "asha", "password": "longenough1", "confirm": "different1"}).status_code == 400
    _signed_in("asha")
    taken = c.post("/signup", data={"username": "ASHA", "password": "longenough1", "confirm": "longenough1"})
    assert taken.status_code == 400 and "taken" in taken.text
    assert c.post("/login", data={"username": "asha", "password": "wrong-password"}).status_code == 401
    ok = c.post("/login", data={"username": "Asha ", "password": "goa-trip-2027"}, follow_redirects=False)
    assert ok.status_code == 303
    assert c.get("/", headers={"accept": "text/html"}, follow_redirects=False).status_code == 200
    c.get("/logout")
    assert c.post("/chat", json={"thread_id": "x", "message": "hi"}).status_code == 401


def test_forged_cookie_rejected(anon):
    import base64

    import app

    c = TestClient(app.app)
    fake = base64.urlsafe_b64encode(b"tester|9999999999|deadbeef").decode()
    c.cookies.set("tt_session", fake)
    assert c.post("/chat", json={"thread_id": "x", "message": "hi"}).status_code == 401


def test_users_cannot_touch_each_others_trips(client):
    trip = {"origin": "Hyderabad", "destination": "Goa", "start_date": "2027-01-10", "end_date": "2027-01-12", "travelers": 2}
    assert client.post("/plan", json={"thread_id": "shared", "trip": trip}).json()["thread_id"] == "shared"
    other = _signed_in("intruder")
    assert other.post("/approve", json={"thread_id": "shared", "approved": True}).status_code == 400
    assert client.post("/approve", json={"thread_id": "shared", "approved": True}).json()["status"] == "BOOKED"


def test_booking_history_is_per_user(client):
    trip = {"origin": "Mumbai", "destination": "Udaipur", "start_date": "2027-02-05", "end_date": "2027-02-07", "travelers": 2}
    client.post("/plan", json={"thread_id": "hist-1", "trip": trip})
    booked = client.post("/approve", json={"thread_id": "hist-1", "approved": True}).json()["booking"]
    history = client.get("/bookings").json()["bookings"]
    assert history[0]["reference"] == booked["reference"] and history[0]["destination"] == "Udaipur"
    assert history[0]["start_date"] == "2027-02-05" and history[0]["total_inr"] > 0 and history[0]["booked_at"]
    # Booking by typing "approve" in the chat is saved too.
    client.post("/chat", json={"thread_id": "hist-2", "message": "Delhi to Jaipur on 20 Feb 2027 for 2 days"})
    client.post("/chat", json={"thread_id": "hist-2", "message": "approve"})
    assert client.get("/bookings").json()["bookings"][0]["destination"] == "Jaipur"
    assert _signed_in("stranger").get("/bookings").json() == {"bookings": []}


def test_language_preference(client):
    assert client.get("/language").json() == {"language": "English"}
    assert client.put("/language", json={"language": "telugu"}).json() == {"language": "Telugu"}
    assert client.get("/language").json() == {"language": "Telugu"}
    r = client.post("/chat", json={"thread_id": "lang-1", "message": "trip to Goa"}).json()
    assert r["status"] == "NEEDS_INFO" and "నగరం" in r["answer"]  # asked in Telugu
    r = client.post("/chat", json={"thread_id": "lang-2", "message": "trip to Goa", "language": "Hindi"}).json()
    assert "शहर" in r["answer"]
    client.put("/language", json={"language": "English"})
