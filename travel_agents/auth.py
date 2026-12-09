"""Login for the hosted app: sign up, sign in, sign out.

- Users live in Postgres (table ``tt_users``) when DATABASE_URL is set, so accounts
  survive Hugging Face Space restarts. Without it they go to a local SQLite file
  (USERS_DB, default ``.data/users.sqlite3``) for development.
- Passwords are never stored: only a salted scrypt hash (Python standard library).
- After sign-in the browser gets an HMAC-signed, HttpOnly session cookie.
  ``AuthMiddleware`` guards every page and API route except the login pages,
  so the Gradio UI, the REST API and /docs all need a signed-in user.
- Optional env vars: SIGNUP_CODE (sign-up then needs this invite code),
  SESSION_SECRET (keeps people signed in across restarts; random if unset).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
from html import escape
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse

log = logging.getLogger(__name__)

COOKIE = "tt_session"
SESSION_DAYS = 7
USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")
MIN_PASSWORD = 8
PUBLIC_PATHS = {"/login", "/signup", "/logout", "/healthz"}


# ---------------- password hashing ----------------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(digest, base64.b64decode(digest_b64))
    except (ValueError, TypeError):
        return False


# ---------------- user store ----------------
class UserStore:
    """Postgres when DATABASE_URL is set, else SQLite. Each call opens a short connection."""

    def __init__(self, database_url: str | None = None, sqlite_path: str | None = None):
        self.url = database_url
        self.sqlite_path = sqlite_path or os.getenv("USERS_DB", ".data/users.sqlite3")
        self._ready = False
        self._lock = threading.Lock()

    @property
    def backend(self) -> str:
        return "postgres" if self.url else "sqlite"

    def _connect(self):
        if self.url:
            import psycopg

            return psycopg.connect(self.url, connect_timeout=10, prepare_threshold=None, autocommit=True)
        if self.sqlite_path != ":memory:":
            Path(self.sqlite_path).parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.sqlite_path, timeout=10)

    def _sql(self, query: str) -> str:
        return query if self.url else query.replace("%s", "?")

    def _setup(self, conn) -> None:
        if self._ready:
            return
        with self._lock:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS tt_users ("
                " username TEXT PRIMARY KEY,"
                " password_hash TEXT NOT NULL,"
                " created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
            )
            if self.url:
                # Supabase exposes public tables through its REST API; with row level security
                # on and no policies, only this server (the table owner) can read the hashes.
                conn.execute("ALTER TABLE tt_users ENABLE ROW LEVEL SECURITY")
            else:
                conn.commit()
            self._ready = True

    def get_hash(self, username: str) -> str | None:
        with self._connect() as conn:
            self._setup(conn)
            row = conn.execute(self._sql("SELECT password_hash FROM tt_users WHERE username = %s"), (username,)).fetchone()
        return row[0] if row else None

    def create(self, username: str, password_hash: str) -> bool:
        """False when the username is taken."""
        with self._connect() as conn:
            self._setup(conn)
            cur = conn.execute(
                self._sql("INSERT INTO tt_users (username, password_hash) VALUES (%s, %s) ON CONFLICT (username) DO NOTHING"),
                (username, password_hash),
            )
            if not self.url:
                conn.commit()
            return cur.rowcount == 1


# ---------------- sessions ----------------
class Sessions:
    def __init__(self, secret: str | None = None):
        self.key = (secret or secrets.token_hex(32)).encode()

    def issue(self, username: str, days: int = SESSION_DAYS) -> str:
        payload = f"{username}|{int(time.time()) + days * 86400}"
        sig = hmac.new(self.key, payload.encode(), hashlib.sha256).hexdigest()
        return base64.urlsafe_b64encode(f"{payload}|{sig}".encode()).decode()

    def read(self, token: str | None) -> str | None:
        if not token:
            return None
        try:
            username, expires, sig = base64.urlsafe_b64decode(token.encode()).decode().split("|")
        except (ValueError, UnicodeDecodeError):
            return None
        good = hmac.new(self.key, f"{username}|{expires}".encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, good) or int(expires) < time.time():
            return None
        return username


class Throttle:
    """Slows down password guessing: 5 failures for a username locks it for 5 minutes."""

    def __init__(self, limit: int = 5, window: int = 300):
        self.limit, self.window = limit, window
        self.fails: dict[str, list[float]] = {}

    def blocked(self, key: str) -> bool:
        now = time.time()
        recent = [t for t in self.fails.get(key, []) if now - t < self.window]
        self.fails[key] = recent
        return len(recent) >= self.limit

    def fail(self, key: str) -> None:
        self.fails.setdefault(key, []).append(time.time())

    def reset(self, key: str) -> None:
        self.fails.pop(key, None)


# ---------------- the auth service ----------------
class Auth:
    def __init__(self, store: UserStore | None = None, secret: str | None = None, signup_code: str | None = None):
        self.store = store or UserStore(os.getenv("DATABASE_URL") or None)
        self.sessions = Sessions(secret if secret is not None else os.getenv("SESSION_SECRET"))
        self.signup_code = signup_code if signup_code is not None else (os.getenv("SIGNUP_CODE") or "")
        self.throttle = Throttle()

    def user_from_cookie_header(self, cookie_header: str) -> str | None:
        for part in cookie_header.split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE:
                return self.sessions.read(value)
        return None

    def user_from_request(self, request) -> str | None:
        return self.sessions.read(request.cookies.get(COOKIE))

    def sign_in(self, username: str, password: str) -> tuple[str | None, str]:
        """(username, "") on success, else (None, error message)."""
        username = username.strip().lower()
        if self.throttle.blocked(username):
            return None, "Too many wrong attempts. Wait 5 minutes and try again."
        try:
            stored = self.store.get_hash(username)
        except Exception:  # database down: say so instead of crashing
            log.exception("user lookup failed")
            return None, "Sign-in is unavailable right now (database error). Please try again shortly."
        if not stored or not verify_password(password, stored):
            self.throttle.fail(username)
            return None, "Wrong username or password."
        self.throttle.reset(username)
        return username, ""

    def sign_up(self, username: str, password: str, confirm: str, code: str = "") -> tuple[str | None, str]:
        username = username.strip().lower()
        if self.signup_code and not hmac.compare_digest(code.strip(), self.signup_code):
            return None, "That invite code is not right. Ask the team for the code."
        if not USERNAME_RE.match(username):
            return None, "Username: 3 to 32 characters, using letters, numbers, dot, dash or underscore."
        if len(password) < MIN_PASSWORD:
            return None, f"Password must be at least {MIN_PASSWORD} characters."
        if password != confirm:
            return None, "The two passwords do not match."
        try:
            created = self.store.create(username, hash_password(password))
        except Exception:
            log.exception("sign-up failed")
            return None, "Sign-up is unavailable right now (database error). Please try again shortly."
        if not created:
            return None, "That username is taken. Pick another one or sign in."
        return username, ""


# ---------------- middleware ----------------
class AuthMiddleware:
    """Pure ASGI middleware, so Gradio's streaming responses pass through untouched."""

    def __init__(self, app, auth: Auth):
        self.app, self.auth = app, auth

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        if path in PUBLIC_PATHS:
            return await self.app(scope, receive, send)
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        user = self.auth.user_from_cookie_header(headers.get("cookie", ""))
        if user:
            scope.setdefault("state", {})["user"] = user
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        if scope.get("method") == "GET" and "text/html" in headers.get("accept", ""):
            return await _send(send, 303, b"", [(b"location", b"/login")])
        return await _send(send, 401, b'{"detail":"Sign in at /login first."}', [(b"content-type", b"application/json")])


async def _send(send, status: int, body: bytes, headers: list[tuple[bytes, bytes]]):
    await send({"type": "http.response.start", "status": status,
                "headers": headers + [(b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


# ---------------- routes ----------------
def _is_https(request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


def session_cookie(request, token: str, max_age: int) -> str:
    cookie = f"{COOKIE}={token}; Path=/; Max-Age={max_age}; HttpOnly"
    if _is_https(request):
        # Hugging Face shows the app inside an iframe on huggingface.co, which needs these flags.
        cookie += "; Secure; SameSite=None; Partitioned"
    else:
        cookie += "; SameSite=Lax"
    return cookie


def add_auth_routes(api, auth: Auth) -> None:
    async def form(request: Request) -> dict[str, str]:
        raw = parse_qs((await request.body()).decode(), keep_blank_values=True)
        return {k: v[0] for k, v in raw.items()}

    def signed_in(request: Request, username: str) -> RedirectResponse:
        resp = RedirectResponse("/", status_code=303)
        resp.headers.append("set-cookie", session_cookie(request, auth.sessions.issue(username), SESSION_DAYS * 86400))
        return resp

    @api.get("/healthz", include_in_schema=False)
    def healthz():
        return PlainTextResponse("ok")

    @api.get("/login", include_in_schema=False)
    def login_page(request: Request, mode: str = "signin"):
        if auth.user_from_request(request):
            return RedirectResponse("/", status_code=303)
        return HTMLResponse(render_login(mode=mode, need_code=bool(auth.signup_code)))

    @api.post("/login", include_in_schema=False)
    async def login_submit(request: Request):
        f = await form(request)
        user, error = auth.sign_in(f.get("username", ""), f.get("password", ""))
        if not user:
            return HTMLResponse(render_login("signin", error, f.get("username", ""), bool(auth.signup_code)), status_code=401)
        return signed_in(request, user)

    @api.get("/signup", include_in_schema=False)
    def signup_page():
        return RedirectResponse("/login?mode=signup", status_code=303)

    @api.post("/signup", include_in_schema=False)
    async def signup_submit(request: Request):
        f = await form(request)
        user, error = auth.sign_up(f.get("username", ""), f.get("password", ""), f.get("confirm", ""), f.get("code", ""))
        if not user:
            return HTMLResponse(render_login("signup", error, f.get("username", ""), bool(auth.signup_code)), status_code=400)
        return signed_in(request, user)

    @api.get("/logout", include_in_schema=False)
    def logout(request: Request):
        resp = RedirectResponse("/login", status_code=303)
        resp.headers.append("set-cookie", session_cookie(request, "", 0))
        return resp


def render_login(mode: str = "signin", error: str = "", username: str = "", need_code: bool = False) -> str:
    signup = mode == "signup"
    err = f'<div class="err">{escape(error)}</div>' if error else ""
    code = ('<label>Invite code<input name="code" autocomplete="off" required></label>' if need_code and signup else "")
    confirm = ('<label>Confirm password<input name="confirm" type="password" autocomplete="new-password" required '
               f'minlength="{MIN_PASSWORD}"></label>' if signup else "")
    action = "/signup" if signup else "/login"
    switch = ('Already have an account? <a href="/login">Sign in</a>' if signup
              else 'New here? <a href="/login?mode=signup">Create an account</a>')
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{'Create account' if signup else 'Sign in'} · Travel Tutor</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,700..900&family=Hind:wght@400;500;600&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 24px;
         font-family: Hind, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; color: #22262A;
         background: #ECEEEA; }}
  .card {{ width: 100%; max-width: 400px; background: #fff; border: 1px solid #D3D7D0; border-radius: 8px; padding: 30px; }}
  .brand {{ display: inline-block; font-family: Archivo, "Arial Narrow", sans-serif; font-stretch: 75%; font-weight: 900;
           font-size: 30px; line-height: 1; color: #000; background: #F6C700; border: 3px solid #000;
           padding: 10px 18px 8px; box-shadow: inset 0 0 0 3px #F6C700, inset 0 0 0 5px #000; }}
  p.sub {{ margin: 16px 0 22px; color: #5B625C; font-size: 15.5px; }}
  label {{ display: block; font-size: 14px; font-weight: 600; margin-bottom: 16px; }}
  input {{ display: block; width: 100%; margin-top: 6px; padding: 10px 12px; font: inherit; font-weight: 400; font-size: 16px;
          border: 1px solid #C4C9C1; border-radius: 4px; }}
  input:focus-visible {{ outline: 3px solid #F6C700; outline-offset: 1px; border-color: #1F4E8C; }}
  button {{ width: 100%; padding: 12px; font: inherit; font-size: 16px; font-weight: 600; color: #fff; background: #1F4E8C;
           border: 0; border-radius: 6px; cursor: pointer; margin-top: 4px; }}
  button:hover {{ background: #15386A; }}
  button:focus-visible, a:focus-visible {{ outline: 3px solid #F6C700; outline-offset: 2px; }}
  .err {{ background: #FAEFF0; color: #7A2832; border-left: 4px solid #8C2F39; padding: 10px 12px;
         font-size: 14.5px; margin-bottom: 16px; }}
  .switch {{ text-align: center; font-size: 14.5px; margin-top: 18px; color: #5B625C; }}
  a {{ color: #1F4E8C; font-weight: 600; }}
</style></head>
<body><main class="card">
  <div class="brand">Travel Tutor</div>
  <p class="sub">{'Create an account to plan trips around India.' if signup else 'Sign in to plan your trip.'}</p>
  {err}
  <form method="post" action="{action}">
    <label>Username<input name="username" value="{escape(username)}" autocomplete="username" required
           minlength="3" maxlength="32" autofocus></label>
    <label>Password<input name="password" type="password" required
           autocomplete="{'new-password' if signup else 'current-password'}"
           {f'minlength="{MIN_PASSWORD}"' if signup else ''}></label>
    {confirm}{code}
    <button type="submit">{'Create account' if signup else 'Sign in'}</button>
  </form>
  <div class="switch">{switch}</div>
</main></body></html>"""


def scoped(username: str, thread_id: str) -> str:
    """Prefix a REST thread id with the user, so one user can't read or approve another's trip."""
    return f"{username}::{thread_id}"
