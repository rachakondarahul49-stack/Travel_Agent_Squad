from travel_agents.auth import Auth, Sessions, UserStore, hash_password, verify_password


def _auth(tmp_path, code=""):
    return Auth(UserStore(None, str(tmp_path / "u.sqlite3")), secret="s", signup_code=code)


def test_password_hash_is_salted_and_verifies():
    a, b = hash_password("goa-trip-2027"), hash_password("goa-trip-2027")
    assert a != b and "goa-trip-2027" not in a
    assert verify_password("goa-trip-2027", a) and not verify_password("goa-trip-2028", a)
    assert not verify_password("x", "garbage")


def test_session_tokens():
    s = Sessions("secret")
    assert s.read(s.issue("asha")) == "asha"
    assert Sessions("other").read(s.issue("asha")) is None
    assert s.read(s.issue("asha", days=-1)) is None
    assert s.read("not-a-token") is None and s.read(None) is None


def test_signup_code(tmp_path):
    auth = _auth(tmp_path, code="IBT2026")
    assert auth.sign_up("asha", "longenough1", "longenough1", "nope")[0] is None
    assert auth.sign_up("asha", "longenough1", "longenough1", "IBT2026")[0] == "asha"


def test_bad_usernames(tmp_path):
    auth = _auth(tmp_path)
    for name in ("ab", "has space", "x" * 40, "<script>"):
        assert auth.sign_up(name, "longenough1", "longenough1")[0] is None


def test_lockout_after_repeated_failures(tmp_path):
    auth = _auth(tmp_path)
    auth.sign_up("asha", "longenough1", "longenough1")
    for _ in range(5):
        assert auth.sign_in("asha", "wrong-guess")[0] is None
    user, error = auth.sign_in("asha", "longenough1")
    assert user is None and "Too many" in error


def test_database_down_gives_message_not_crash(tmp_path):
    auth = Auth(UserStore("postgresql://nobody@127.0.0.1:1/none"), secret="s")
    user, error = auth.sign_in("asha", "longenough1")
    assert user is None and "unavailable" in error


def test_cookie_flags_on_https_for_hf_iframe():
    from types import SimpleNamespace

    from travel_agents.auth import session_cookie

    https = SimpleNamespace(headers={"x-forwarded-proto": "https"}, url=SimpleNamespace(scheme="http"))
    local = SimpleNamespace(headers={}, url=SimpleNamespace(scheme="http"))
    assert "SameSite=None" in session_cookie(https, "t", 60) and "Secure" in session_cookie(https, "t", 60)
    assert "SameSite=Lax" in session_cookie(local, "t", 60) and "Secure" not in session_cookie(local, "t", 60)
