"""Per-user data kept next to the login table: booking history and reply language.

Same database as ``auth.UserStore``: Postgres (Supabase) when DATABASE_URL is
set, else the SQLite file at USERS_DB. Tables:

* ``tt_bookings``  one row per booked trip (details as JSON), newest first.
* ``tt_settings``  one row per user with the reply language.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from travel_agents import i18n
from travel_agents.auth import UserStore


class UserData(UserStore):
    def _setup(self, conn) -> None:
        if self._ready:
            return
        with self._lock:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS tt_bookings ("
                " username TEXT NOT NULL,"
                " reference TEXT,"
                " details TEXT NOT NULL,"
                " booked_at TEXT NOT NULL)"
            )
            conn.execute("CREATE INDEX IF NOT EXISTS tt_bookings_user ON tt_bookings (username, booked_at)")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS tt_settings ("
                " username TEXT PRIMARY KEY,"
                " language TEXT NOT NULL DEFAULT 'English')"
            )
            if self.url:  # keep them out of Supabase's public REST API (see UserStore)
                conn.execute("ALTER TABLE tt_bookings ENABLE ROW LEVEL SECURITY")
                conn.execute("ALTER TABLE tt_settings ENABLE ROW LEVEL SECURITY")
            else:
                conn.commit()
            self._ready = True

    # ---------------- booking history ----------------
    def add_booking(self, username: str, record: dict[str, Any]) -> None:
        booked_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            self._setup(conn)
            conn.execute(
                self._sql("INSERT INTO tt_bookings (username, reference, details, booked_at) VALUES (%s, %s, %s, %s)"),
                (username, record.get("reference"), json.dumps(record), booked_at),
            )
            if not self.url:
                conn.commit()

    def bookings(self, username: str, limit: int = 50) -> list[dict[str, Any]]:
        """This user's booked trips, newest first, each with ``booked_at``."""
        with self._connect() as conn:
            self._setup(conn)
            rows = conn.execute(
                self._sql("SELECT details, booked_at FROM tt_bookings WHERE username = %s ORDER BY booked_at DESC LIMIT %s"),
                (username, limit),
            ).fetchall()
        return [{**json.loads(details), "booked_at": booked_at} for details, booked_at in rows]

    # ---------------- settings ----------------
    def language(self, username: str) -> str:
        with self._connect() as conn:
            self._setup(conn)
            row = conn.execute(self._sql("SELECT language FROM tt_settings WHERE username = %s"), (username,)).fetchone()
        return i18n.normalize(row[0]) if row else i18n.DEFAULT

    def set_language(self, username: str, language: str) -> str:
        language = i18n.normalize(language)
        with self._connect() as conn:
            self._setup(conn)
            conn.execute(
                self._sql("INSERT INTO tt_settings (username, language) VALUES (%s, %s) "
                          "ON CONFLICT (username) DO UPDATE SET language = excluded.language"),
                (username, language),
            )
            if not self.url:
                conn.commit()
        return language
