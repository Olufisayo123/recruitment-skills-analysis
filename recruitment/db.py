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
    created_at TEXT NOT NULL,
    trace_id TEXT
);
CREATE TABLE IF NOT EXISTS trace_spans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trace_id TEXT NOT NULL,
    span_id TEXT NOT NULL,
    parent_span_id TEXT,
    analysis_id INTEGER REFERENCES analyses(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    duration_ms REAL,
    status TEXT NOT NULL,
    error_type TEXT,
    attributes TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_trace_spans_trace ON trace_spans(trace_id);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trace_id TEXT,
    analysis_id INTEGER REFERENCES analyses(id) ON DELETE CASCADE,
    severity TEXT NOT NULL,
    rule TEXT NOT NULL,
    message TEXT NOT NULL,
    value TEXT,
    threshold TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alerts_created ON alerts(created_at);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER REFERENCES analyses(id) ON DELETE CASCADE,
    rating INTEGER NOT NULL,
    usefulness TEXT,
    comment TEXT,
    reviewer_role TEXT,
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
    # Migration for databases created before tracing existed.
    columns = {r["name"] for r in conn.execute("PRAGMA table_info(ai_runs)")}
    if "trace_id" not in columns:
        conn.execute("ALTER TABLE ai_runs ADD COLUMN trace_id TEXT")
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
    durations = [r["duration_ms"] for r in conn.execute(
        "SELECT duration_ms FROM ai_runs ORDER BY duration_ms")]
    p95_duration = 0
    if durations:
        import math
        p95_duration = durations[max(0, math.ceil(0.95 * len(durations)) - 1)]
    fallback_runs = conn.execute(
        "SELECT COUNT(*) AS n FROM ai_runs WHERE engine = 'local-fallback'"
    ).fetchone()["n"]
    feedback = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(AVG(rating), 0) AS avg_rating FROM feedback"
    ).fetchone()
    alert_counts = {r["severity"]: r["n"] for r in conn.execute(
        "SELECT severity, COUNT(*) AS n FROM alerts GROUP BY severity")}
    return {
        **dict(agg),
        "p95_duration_ms": p95_duration,
        "fallback_runs": fallback_runs,
        "reviewed_items": reviewed_count,
        "confirmed_items": reviewed["confirmed"] or 0,
        # Accuracy proxy: how often a human reviewer agreed with the AI verdict.
        "reviewer_agreement": (reviewed["confirmed"] / reviewed_count) if reviewed_count else None,
        "pending_review_items": pending,
        "alert_counts": alert_counts,
        "feedback_count": feedback["n"],
        "feedback_avg_rating": round(feedback["avg_rating"], 2) if feedback["n"] else None,
        "recent_alerts": rows(conn.execute(
            "SELECT * FROM alerts ORDER BY id DESC LIMIT 20")),
        "recent_runs": rows(conn.execute(
            "SELECT * FROM ai_runs ORDER BY id DESC LIMIT 20")),
    }


def save_trace(conn: sqlite3.Connection, tracer, analysis_id: int | None) -> None:
    conn.executemany(
        """INSERT INTO trace_spans (trace_id, span_id, parent_span_id, analysis_id,
           name, started_at, ended_at, duration_ms, status, error_type, attributes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [(s.trace_id, s.span_id, s.parent_span_id, analysis_id, s.name,
          s.started_at, s.ended_at, s.duration_ms, s.status, s.error_type,
          json.dumps(s.attributes)) for s in tracer.spans])


def save_alerts(conn: sqlite3.Connection, alerts: list[dict], trace_id: str,
                analysis_id: int | None) -> None:
    conn.executemany(
        """INSERT INTO alerts (trace_id, analysis_id, severity, rule, message,
           value, threshold, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        [(trace_id, analysis_id, a["severity"], a["rule"], a["message"],
          None if a.get("value") is None else str(a["value"]),
          None if a.get("threshold") is None else str(a["threshold"]),
          now()) for a in alerts])


def get_trace(conn: sqlite3.Connection, trace_id: str) -> dict | None:
    spans = rows(conn.execute(
        "SELECT * FROM trace_spans WHERE trace_id = ? ORDER BY id", (trace_id,)))
    if not spans:
        return None
    for span in spans:
        span["attributes"] = json.loads(span["attributes"])
    return {
        "trace_id": trace_id,
        "analysis_id": spans[0]["analysis_id"],
        "spans": spans,
        "alerts": rows(conn.execute(
            "SELECT * FROM alerts WHERE trace_id = ? ORDER BY id", (trace_id,))),
    }
