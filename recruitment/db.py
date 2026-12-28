"""SQLite storage. One file, no external database to install."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.environ.get("DATABASE_PATH", "recruitment.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    cv_text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    candidate_id INTEGER NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
    score INTEGER NOT NULL,
    summary TEXT NOT NULL,
    strengths TEXT NOT NULL,
    gaps TEXT NOT NULL,
    probes TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS analysis_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    skill TEXT NOT NULL,
    category TEXT NOT NULL,
    requirement TEXT NOT NULL,
    verdict TEXT NOT NULL,
    confidence REAL NOT NULL,
    jd_evidence TEXT NOT NULL,
    cv_evidence TEXT NOT NULL,
    explanation TEXT NOT NULL,
    needs_review INTEGER NOT NULL DEFAULT 0,
    review_status TEXT NOT NULL DEFAULT 'pending',
    reviewer_verdict TEXT,
    reviewer_note TEXT
);
CREATE TABLE IF NOT EXISTS ai_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    engine TEXT NOT NULL,
    model TEXT NOT NULL,
    duration_ms INTEGER NOT NULL,
    mean_confidence REAL NOT NULL,
    input_chars INTEGER NOT NULL,
    output_chars INTEGER NOT NULL,
    estimated_tokens INTEGER NOT NULL,
    estimated_cost_usd REAL NOT NULL,
    created_at TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def rows(cursor) -> list[dict]:
    return [dict(r) for r in cursor.fetchall()]


def get_analysis(conn: sqlite3.Connection, analysis_id: int) -> dict | None:
    row = conn.execute(
        """SELECT a.*, r.title AS role_title, c.name AS candidate_name
           FROM analyses a
           JOIN roles r ON r.id = a.role_id
           JOIN candidates c ON c.id = a.candidate_id
           WHERE a.id = ?""",
        (analysis_id,),
    ).fetchone()
    if row is None:
        return None
    analysis = dict(row)
    for field in ("strengths", "gaps", "probes"):
        analysis[field] = json.loads(analysis[field])
    analysis["items"] = rows(conn.execute(
        "SELECT * FROM analysis_items WHERE analysis_id = ? ORDER BY id", (analysis_id,)))
    run = conn.execute(
        "SELECT * FROM ai_runs WHERE analysis_id = ? ORDER BY id DESC LIMIT 1",
        (analysis_id,)).fetchone()
    analysis["run"] = dict(run) if run else None
    return analysis


def monitor_stats(conn: sqlite3.Connection) -> dict:
    agg = conn.execute(
        """SELECT COUNT(*) AS runs,
                  COALESCE(AVG(duration_ms), 0) AS avg_duration_ms,
                  COALESCE(AVG(mean_confidence), 0) AS avg_confidence,
                  COALESCE(SUM(estimated_tokens), 0) AS total_tokens,
                  COALESCE(SUM(estimated_cost_usd), 0) AS total_cost_usd,
                  COALESCE(SUM(input_chars), 0) AS total_input_chars
           FROM ai_runs""").fetchone()
    reviewed = conn.execute(
        """SELECT COUNT(*) AS reviewed,
                  SUM(CASE WHEN review_status = 'confirmed' THEN 1 ELSE 0 END) AS confirmed
           FROM analysis_items WHERE review_status IN ('confirmed', 'overridden')""").fetchone()
    pending = conn.execute(
        "SELECT COUNT(*) AS n FROM analysis_items WHERE needs_review = 1 AND review_status = 'pending'"
    ).fetchone()["n"]
    reviewed_count = reviewed["reviewed"] or 0
    return {
        **dict(agg),
        "reviewed_items": reviewed_count,
        "confirmed_items": reviewed["confirmed"] or 0,
        # Accuracy proxy: how often a human reviewer agreed with the AI verdict.
        "reviewer_agreement": (reviewed["confirmed"] / reviewed_count) if reviewed_count else None,
        "pending_review_items": pending,
        "recent_runs": rows(conn.execute(
            "SELECT * FROM ai_runs ORDER BY id DESC LIMIT 20")),
    }
