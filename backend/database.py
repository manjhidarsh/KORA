"""
database.py
===========
SQLite persistence for chat sessions, messages, and answer feedback.
Features #4 (session management) and #7 (per-answer feedback).

Why SQLite: zero-config, file-based, ships with Python, perfect for a local
single-user app. No server, no extra dependency, persists across restarts.

Tables:
  sessions(id, title, created_at, updated_at, message_count)
  messages(id, session_id, role, content, sources_json, created_at)
  feedback(id, session_id, question, answer, feedback, created_at)

Connection strategy: open a fresh connection per call. SQLite handles this well,
keeps things thread-safe under FastAPI's threadpool, and avoids stale handles.
"""

from __future__ import annotations

import os
import json
import uuid
import sqlite3
import datetime
from typing import List, Dict, Any, Optional

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(_THIS_DIR, os.getenv("DB_PATH", "./kora.db"))


def _now() -> str:
    """UTC ISO timestamp — sortable and timezone-unambiguous."""
    return datetime.datetime.utcnow().isoformat()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # rows behave like dicts
    conn.execute("PRAGMA foreign_keys = ON")  # cascade message deletes
    return conn


def init_db() -> None:
    """Create tables if they don't exist. Safe to call on every startup."""
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id            TEXT PRIMARY KEY,
                title         TEXT NOT NULL,
                created_at    TEXT NOT NULL,
                updated_at    TEXT NOT NULL,
                message_count INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS messages (
                id           TEXT PRIMARY KEY,
                session_id   TEXT NOT NULL,
                role         TEXT NOT NULL,
                content      TEXT NOT NULL,
                sources_json TEXT,
                created_at   TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS feedback (
                id         TEXT PRIMARY KEY,
                session_id TEXT,
                question   TEXT NOT NULL,
                answer     TEXT NOT NULL,
                feedback   TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )


# --------------------------------------------------------------------------- #
# Sessions
# --------------------------------------------------------------------------- #
def create_session(title: str = "New Chat") -> Dict[str, Any]:
    sid = uuid.uuid4().hex
    ts = _now()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO sessions (id, title, created_at, updated_at, message_count) "
            "VALUES (?, ?, ?, ?, 0)",
            (sid, title, ts, ts),
        )
    return {"id": sid, "title": title, "created_at": ts, "updated_at": ts, "message_count": 0}


def list_sessions() -> List[Dict[str, Any]]:
    """Most-recently-updated first — matches the ChatGPT-style sidebar order."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM sessions ORDER BY updated_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_session(session_id: str) -> bool:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        # messages cascade-delete via the foreign key.
    return cur.rowcount > 0


def session_exists(session_id: str) -> bool:
    with _connect() as conn:
        row = conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return row is not None


# --------------------------------------------------------------------------- #
# Messages
# --------------------------------------------------------------------------- #
def add_message(
    session_id: str,
    role: str,
    content: str,
    sources: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Append a message to a session.

    Side effects: bumps the session's message_count + updated_at, and auto-titles
    the session from the first *user* message (ChatGPT-style).
    """
    mid = uuid.uuid4().hex
    ts = _now()
    sources_json = json.dumps(sources) if sources else None

    with _connect() as conn:
        conn.execute(
            "INSERT INTO messages (id, session_id, role, content, sources_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (mid, session_id, role, content, sources_json, ts),
        )

        # Auto-title: if this is the first user message and the title is still the
        # default, derive a short title from the question.
        if role == "user":
            row = conn.execute(
                "SELECT title, message_count FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if row and row["title"] == "New Chat":
                conn.execute(
                    "UPDATE sessions SET title = ? WHERE id = ?",
                    (_make_title(content), session_id),
                )

        conn.execute(
            "UPDATE sessions SET message_count = message_count + 1, updated_at = ? WHERE id = ?",
            (ts, session_id),
        )

    return {"id": mid, "session_id": session_id, "role": role, "content": content,
            "sources": sources or [], "created_at": ts}


def get_messages(session_id: str) -> List[Dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM messages WHERE session_id = ? ORDER BY created_at ASC",
            (session_id,),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        # Deserialize sources back into a list for the frontend.
        d["sources"] = json.loads(d.pop("sources_json")) if d.get("sources_json") else []
        out.append(d)
    return out


def _make_title(text: str, max_len: int = 48) -> str:
    """Turn the first question into a compact session title."""
    title = " ".join(text.strip().split())
    return title[: max_len - 1] + "…" if len(title) > max_len else title


# --------------------------------------------------------------------------- #
# Feedback (Feature #7)
# --------------------------------------------------------------------------- #
def add_feedback(
    question: str,
    answer: str,
    feedback: str,
    session_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Store a 👍/👎 rating for one answer. `feedback` is 'helpful' | 'not_helpful'."""
    if feedback not in ("helpful", "not_helpful"):
        raise ValueError("feedback must be 'helpful' or 'not_helpful'")
    fid = uuid.uuid4().hex
    ts = _now()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO feedback (id, session_id, question, answer, feedback, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (fid, session_id, question, answer, feedback, ts),
        )
    return {"id": fid, "feedback": feedback, "created_at": ts}
