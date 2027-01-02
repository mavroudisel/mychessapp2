"""Lightweight SQLite usage analytics tracker (zero extra dependencies).

Stores anonymized/Lichess-username activity events locally in
`user_profiles/usage_stats.db` so admins can see who connects, device split,
and which features are used (logins, bot games, AI reviews, trainings, etc.).
Never stores passwords, OAuth tokens, or API keys.
"""

from __future__ import annotations

import os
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
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS llm_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            user_id TEXT NOT NULL,
            model TEXT NOT NULL,
            kind TEXT NOT NULL,
            prompt_tokens INTEGER NOT NULL DEFAULT 0,
            output_tokens INTEGER NOT NULL DEFAULT 0,
            total_tokens INTEGER NOT NULL DEFAULT 0,
            is_user_key INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    # Safe schema migration for existing DBs created before is_user_key existed
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(llm_usage)").fetchall()}
    if "is_user_key" not in cols:
        conn.execute("ALTER TABLE llm_usage ADD COLUMN is_user_key INTEGER NOT NULL DEFAULT 0")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_llm_ts ON llm_usage(ts)")
    return conn


def log_llm_usage(
    user_id: str,
    model: str,
    usage: dict[str, int] | None,
    kind: str = "comment",
    is_user_key: bool = False,
    db_path: Path = DB_PATH,
) -> None:
    """Record Gemini token usage safely (separating server key vs user BYO key)."""
    if not usage:
        return
    prompt_t = int(usage.get("prompt_tokens", 0) or 0)
    output_t = int(usage.get("output_tokens", 0) or 0)
    total_t = int(usage.get("total_tokens", prompt_t + output_t) or 0)
    if total_t <= 0:
        return
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        with _LOCK:
            conn = _connect(db_path)
            try:
                conn.execute(
                    """
                    INSERT INTO llm_usage (ts, user_id, model, kind, prompt_tokens, output_tokens, total_tokens, is_user_key)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        now,
                        (user_id or "guest")[:64],
                        (model or "gemini")[:48],
                        (kind or "comment")[:24],
                        prompt_t,
                        output_t,
                        total_t,
                        1 if is_user_key else 0,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
    except sqlite3.Error:
        return


def get_llm_quota_status(db_path: Path = DB_PATH) -> dict[str, Any]:
    """Check rolling 24h server-key usage against the 1/3 free-tier safety guard."""
    token_limit_free = max(1, int(os.getenv("GEMINI_FREE_DAILY_TOKEN_LIMIT", "1000000")))
    request_limit_free = max(1, int(os.getenv("GEMINI_FREE_DAILY_REQUEST_LIMIT", "250")))
    try:
        guard_fraction = float(os.getenv("GEMINI_GUARD_FRACTION", str(1.0 / 3.0)))
    except ValueError:
        guard_fraction = 1.0 / 3.0
    guard_fraction = max(0.05, min(1.0, guard_fraction))

    token_guard_limit = max(1, int(token_limit_free * guard_fraction))
    request_guard_limit = max(1, int(request_limit_free * guard_fraction))
    cutoff_24h = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")

    tokens_24h = 0
    requests_24h = 0
    try:
        with _LOCK:
            conn = _connect(db_path)
            try:
                row = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt, COALESCE(SUM(total_tokens), 0) AS tok
                    FROM llm_usage
                    WHERE ts >= ? AND is_user_key = 0
                    """,
                    (cutoff_24h,),
                ).fetchone()
                requests_24h = int(row["cnt"] or 0)
                tokens_24h = int(row["tok"] or 0)
            finally:
                conn.close()
    except sqlite3.Error:
        pass

    reason: str | None = None
    if tokens_24h >= token_guard_limit:
        reason = "tokens"
    elif requests_24h >= request_guard_limit:
        reason = "requests"

    return {
        "tokens_24h": tokens_24h,
        "requests_24h": requests_24h,
        "token_limit_free": token_limit_free,
        "request_limit_free": request_limit_free,
        "token_guard_limit": token_guard_limit,
        "request_guard_limit": request_guard_limit,
        "guard_fraction": round(guard_fraction, 4),
        "token_pct_of_free": round((tokens_24h / token_limit_free) * 100.0, 2),
        "request_pct_of_free": round((requests_24h / request_limit_free) * 100.0, 2),
        "guard_triggered": reason is not None,
        "reason": reason,
    }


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

            llm_tot = conn.execute(
                """
                SELECT
                    COUNT(*) AS calls,
                    COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                    COALESCE(SUM(output_tokens), 0) AS output_tokens,
                    COALESCE(SUM(total_tokens), 0) AS total_tokens
                FROM llm_usage
                """
            ).fetchone()
            llm_24h = conn.execute(
                "SELECT COALESCE(SUM(total_tokens), 0) FROM llm_usage WHERE ts >= ?",
                (cutoff_24h,),
            ).fetchone()[0]
            llm_by_kind_rows = conn.execute(
                "SELECT kind, COALESCE(SUM(total_tokens), 0) AS tok FROM llm_usage GROUP BY kind ORDER BY tok DESC"
            ).fetchall()
            llm_by_kind = {r["kind"]: int(r["tok"]) for r in llm_by_kind_rows}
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
        "llm_tokens": {
            "calls": int(llm_tot["calls"] or 0),
            "prompt_tokens": int(llm_tot["prompt_tokens"] or 0),
            "output_tokens": int(llm_tot["output_tokens"] or 0),
            "total_tokens": int(llm_tot["total_tokens"] or 0),
            "tokens_24h": int(llm_24h or 0),
            "by_kind": llm_by_kind,
            "quota": get_llm_quota_status(db_path),
        },
        "actions": actions,
        "devices": devices,
        "users": users,
        "recent": recent,
    }
