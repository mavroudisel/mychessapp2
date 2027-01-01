"""Lightweight SQLite usage analytics tracker (zero extra dependencies).

Stores anonymized/Lichess-username activity events locally in
`user_profiles/usage_stats.db` so admins can see who connects, device split,
and which features are used (logins, bot games, AI reviews, trainings, etc.).
Never stores passwords, OAuth tokens, or API keys.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DB_PATH = Path("user_profiles") / "usage_stats.db"
_LOCK = threading.Lock()


def _detect_device(user_agent: str) -> str:
    ua = (user_agent or "").lower()
    if any(k in ua for k in ("ipad", "tablet", "playbook", "silk")):
        return "tablet"
    if any(k in ua for k in ("mobi", "android", "iphone", "ipod")):
        return "mobile"
    return "desktop"


def _connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            user_id TEXT NOT NULL,
            is_authenticated INTEGER NOT NULL DEFAULT 0,
            action TEXT NOT NULL,
            device TEXT NOT NULL,
            detail TEXT DEFAULT ''
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id)")
    return conn


def log_event(
    user_id: str,
    action: str,
    is_authenticated: bool = False,
    user_agent: str = "",
    detail: str = "",
    db_path: Path = DB_PATH,
) -> None:
    """Record a usage event safely (never raises into request handlers)."""
    clean_user = (user_id or "guest").strip()[:64]
    clean_action = (action or "unknown").strip()[:48]
    clean_detail = (detail or "").strip()[:160]
    device = _detect_device(user_agent)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        with _LOCK:
            conn = _connect(db_path)
            try:
                conn.execute(
                    "INSERT INTO events (ts, user_id, is_authenticated, action, device, detail) VALUES (?, ?, ?, ?, ?, ?)",
                    (now, clean_user, 1 if is_authenticated else 0, clean_action, device, clean_detail),
                )
                conn.commit()
            finally:
                conn.close()
    except sqlite3.Error:
        return


def get_stats_summary(db_path: Path = DB_PATH) -> dict[str, Any]:
    """Return aggregate usage metrics, per-user table, device split, and recent feed."""
    cutoff_24h = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
    cutoff_7d = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(timespec="seconds")

    with _LOCK:
        conn = _connect(db_path)
        try:
            total_events = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            unique_users = conn.execute("SELECT COUNT(DISTINCT user_id) FROM events").fetchone()[0]
            auth_users = conn.execute(
                "SELECT COUNT(DISTINCT user_id) FROM events WHERE is_authenticated = 1"
            ).fetchone()[0]
            active_24h = conn.execute(
                "SELECT COUNT(DISTINCT user_id) FROM events WHERE ts >= ?", (cutoff_24h,)
            ).fetchone()[0]
            active_7d = conn.execute(
                "SELECT COUNT(DISTINCT user_id) FROM events WHERE ts >= ?", (cutoff_7d,)
            ).fetchone()[0]

            action_rows = conn.execute(
                "SELECT action, COUNT(*) AS cnt FROM events GROUP BY action ORDER BY cnt DESC"
            ).fetchall()
            actions = {r["action"]: int(r["cnt"]) for r in action_rows}

            device_rows = conn.execute(
                "SELECT device, COUNT(*) AS cnt FROM events GROUP BY device ORDER BY cnt DESC"
            ).fetchall()
            devices = {r["device"]: int(r["cnt"]) for r in device_rows}

            user_rows = conn.execute(
                """
                SELECT
                    user_id,
                    MAX(is_authenticated) AS is_auth,
                    MIN(ts) AS first_seen,
                    MAX(ts) AS last_seen,
                    COUNT(*) AS total_actions,
                    SUM(CASE WHEN action = 'login' THEN 1 ELSE 0 END) AS logins,
                    SUM(CASE WHEN action = 'review_game' THEN 1 ELSE 0 END) AS reviews,
                    SUM(CASE WHEN action = 'play_bot' THEN 1 ELSE 0 END) AS bot_games,
                    SUM(CASE WHEN action = 'train_profile' THEN 1 ELSE 0 END) AS trainings
                FROM events
                GROUP BY user_id
                ORDER BY last_seen DESC
                LIMIT 100
                """
            ).fetchall()
            users = [
                {
                    "user_id": r["user_id"],
                    "is_authenticated": bool(r["is_auth"]),
                    "first_seen": r["first_seen"],
                    "last_seen": r["last_seen"],
                    "total_actions": int(r["total_actions"]),
                    "logins": int(r["logins"] or 0),
                    "reviews": int(r["reviews"] or 0),
                    "bot_games": int(r["bot_games"] or 0),
                    "trainings": int(r["trainings"] or 0),
                }
                for r in user_rows
            ]

            recent_rows = conn.execute(
                "SELECT ts, user_id, is_authenticated, action, device, detail FROM events ORDER BY id DESC LIMIT 50"
            ).fetchall()
            recent = [
                {
                    "ts": r["ts"],
                    "user_id": r["user_id"],
                    "is_authenticated": bool(r["is_authenticated"]),
                    "action": r["action"],
                    "device": r["device"],
                    "detail": r["detail"],
                }
                for r in recent_rows
            ]
        finally:
            conn.close()

    return {
        "totals": {
            "total_events": int(total_events),
            "unique_users": int(unique_users),
            "authenticated_users": int(auth_users),
            "active_24h": int(active_24h),
            "active_7d": int(active_7d),
            "reviews": int(actions.get("review_game", 0)),
            "bot_games": int(actions.get("play_bot", 0)),
            "trainings": int(actions.get("train_profile", 0)),
        },
        "actions": actions,
        "devices": devices,
        "users": users,
        "recent": recent,
    }
