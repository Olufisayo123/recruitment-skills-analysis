"""HTTP API + static file server, using only the Python standard library."""
from __future__ import annotations

import base64
import binascii
import hmac
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from . import __version__, db
from .analysis import analyse, score_items, summarise
from .documents import ExtractionError, extract_text
from .guardrails import guardrail_alerts, redact_pii, scan_documents
from .observability import Tracer, alert_thresholds, error_alert, evaluate_alerts, send_webhook
from .skills import quote_is_verbatim

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css",
                 ".js": "text/javascript", ".svg": "image/svg+xml"}


def report_markdown(analysis: dict) -> str:
    lines = [
        f"# Skills-gap report — {analysis['candidate_name']} for {analysis['role_title']}",
        "",
        f"**Match score:** {analysis['score']}/100  ",
        f"**Summary:** {analysis['summary']}",
        "",
        f"**Strengths:** {', '.join(analysis['strengths']) or '—'}  ",
        f"**Gaps / partial:** {', '.join(analysis['gaps']) or '—'}",
        "",
        "## Evidence matrix",
        "",
    ]
    for item in analysis["items"]:
        verdict = item["reviewer_verdict"] or item["verdict"]
        lines += [
            f"### {item['skill']} — {verdict} (confidence {item['confidence']:.0%})",
            f"- Requirement: {redact_pii(item['requirement'])}",
            f"- Job description evidence: “{redact_pii(item['jd_evidence'])}”" if item["jd_evidence"] else "- Job description evidence: —",
            f"- CV evidence: “{redact_pii(item['cv_evidence'])}”" if item["cv_evidence"] else "- CV evidence: not mentioned in the CV",
            f"- Explanation: {redact_pii(item['explanation'])}",
        ]
        if item["needs_review"]:
            lines.append(f"- Human review: {item['review_status']}"
                         + (f" — {item['reviewer_note']}" if item["reviewer_note"] else ""))
        lines.append("")
    lines += ["## Suggested interview probes", ""]
    lines += [f"- {p}" for p in analysis["probes"]] or ["- None."]
    lines += ["", "_Generated as decision support only. A human reviewer makes the final decision._"]
    return "\n".join(lines)


class Handler(BaseHTTPRequestHandler):
    # -- helpers -----------------------------------------------------------
    def send_security_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; "
                         "style-src 'self' 'unsafe-inline'")

    def send_json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_security_headers()
        self.end_headers()
        self.wfile.write(body)

    def authorized(self) -> bool:
        """Optional HTTP Basic auth for deployments.

        Set APP_PASSWORD (and optionally APP_USERNAME, default "admin") to
        require sign-in. Without it the app is open, which is only safe on
        localhost or behind an authenticating reverse proxy / VPN.
        /healthz stays public for load-balancer checks.
        """
        password = os.environ.get("APP_PASSWORD", "")
        if not password:
            return True
        if urlparse(self.path).path == "/healthz":
            return True
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            decoded = base64.b64decode(header[6:], validate=True).decode()
        except (binascii.Error, UnicodeDecodeError, ValueError):
            return False
        username, _, supplied = decoded.partition(":")
        expected_user = os.environ.get("APP_USERNAME", "admin")
        return (hmac.compare_digest(username, expected_user)
                and hmac.compare_digest(supplied, password))

    def require_auth(self) -> bool:
        if self.authorized():
            return True
        body = json.dumps({"error": "authentication required"}).encode()
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Recruitment Skills Analysis"')
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_security_headers()
        self.end_headers()
        self.wfile.write(body)
        return False

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length) or b"{}")

    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    # -- routing -----------------------------------------------------------
    def do_GET(self):
        if not self.require_auth():
            return
        path = urlparse(self.path).path
        conn = db.connect()
        try:
            if path == "/healthz":
                conn.execute("SELECT 1")
                return self.send_json({
                    "status": "ok", "version": __version__,
                    "database": "ok",
                    "llm_configured": bool(os.environ.get("LLM_API_KEY")
                                           or os.environ.get("OPENAI_API_KEY")),
                    "auth_enabled": bool(os.environ.get("APP_PASSWORD")),
                })
            if path == "/api/version":
                return self.send_json({"name": "recruitment-skills-analysis",
                                       "version": __version__})
            if path == "/api/roles":
                return self.send_json(db.rows(conn.execute("SELECT * FROM roles ORDER BY id DESC")))
            if path == "/api/candidates":
                return self.send_json(db.rows(conn.execute("SELECT * FROM candidates ORDER BY id DESC")))
            if path == "/api/analyses":
                return self.send_json(db.rows(conn.execute(
                    """SELECT a.id, a.score, a.summary, a.created_at,
                              r.title AS role_title, c.name AS candidate_name
                       FROM analyses a JOIN roles r ON r.id = a.role_id
                       JOIN candidates c ON c.id = a.candidate_id
                       ORDER BY a.id DESC""")))
            if path == "/api/review-queue":
                return self.send_json(db.rows(conn.execute(
                    """SELECT i.*, r.title AS role_title, c.name AS candidate_name
                       FROM analysis_items i
                       JOIN analyses a ON a.id = i.analysis_id
                       JOIN roles r ON r.id = a.role_id
                       JOIN candidates c ON c.id = a.candidate_id
                       WHERE i.needs_review = 1 AND i.review_status = 'pending'
                       ORDER BY i.confidence ASC""")))
            if path == "/api/monitor":
                stats = db.monitor_stats(conn)
                stats["alert_thresholds"] = alert_thresholds()
                return self.send_json(stats)
            if path == "/api/feedback":
                return self.send_json(db.rows(conn.execute(
                    "SELECT * FROM feedback ORDER BY id DESC LIMIT 100")))
            if path == "/api/alerts":
                return self.send_json(db.rows(conn.execute(
                    "SELECT * FROM alerts ORDER BY id DESC LIMIT 100")))
            if path.startswith("/api/traces/"):
                trace = db.get_trace(conn, path.removeprefix("/api/traces/"))
                return self.send_json(trace or {"error": "not found"},
                                      200 if trace else 404)
            if path.startswith("/api/analyses/"):
                tail = path.removeprefix("/api/analyses/")
                if tail.endswith("/report.md"):
                    analysis = db.get_analysis(conn, int(tail.removesuffix("/report.md")))
                    if not analysis:
                        return self.send_json({"error": "not found"}, 404)
                    body = report_markdown(analysis).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/markdown; charset=utf-8")
                    self.send_header("Content-Disposition",
                                     f'attachment; filename="skills-gap-report-{analysis["id"]}.md"')
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                analysis = db.get_analysis(conn, int(tail))
                return self.send_json(analysis or {"error": "not found"},
                                      200 if analysis else 404)
            return self.serve_static(path)
        except (ValueError, json.JSONDecodeError) as exc:
            return self.send_json({"error": str(exc)}, 400)
        finally:
            conn.close()

    def do_POST(self):
        if not self.require_auth():
            return
        path = urlparse(self.path).path
        conn = db.connect()
        try:
            body = self.read_json()
            if path == "/api/extract":
                # Upload a PDF/DOCX/TXT/MD file (base64) and get its text back
                # for review before it is saved as a role or candidate.
                filename = str(body.get("filename", ""))
                encoded = str(body.get("content_base64", ""))
                if not filename or not encoded:
                    return self.send_json(
                        {"error": "filename and content_base64 are required"}, 400)
                try:
                    data = base64.b64decode(encoded, validate=True)
                except (binascii.Error, ValueError):
                    return self.send_json({"error": "content_base64 is not valid base64"}, 400)
                try:
                    text = extract_text(filename, data)
                except ExtractionError as exc:
                    return self.send_json({"error": str(exc)}, 422)
                return self.send_json({"filename": filename, "text": text,
                                       "characters": len(text)})

            if path == "/api/roles":
                title, description = body.get("title", "").strip(), body.get("description", "").strip()
                if not title or not description:
                    return self.send_json({"error": "title and description are required"}, 400)
                cur = conn.execute(
                    "INSERT INTO roles (title, description, created_at) VALUES (?, ?, ?)",
                    (title, description, db.now()))
                conn.commit()
                return self.send_json({"id": cur.lastrowid}, 201)

            if path == "/api/candidates":
                name, cv_text = body.get("name", "").strip(), body.get("cv_text", "").strip()
                if not name or not cv_text:
                    return self.send_json({"error": "name and cv_text are required"}, 400)
                cur = conn.execute(
                    "INSERT INTO candidates (name, cv_text, created_at) VALUES (?, ?, ?)",
                    (name, cv_text, db.now()))
                conn.commit()
                return self.send_json({"id": cur.lastrowid}, 201)

            if path == "/api/analyses":
                role = conn.execute("SELECT * FROM roles WHERE id = ?",
                                    (body.get("role_id"),)).fetchone()
                candidate = conn.execute("SELECT * FROM candidates WHERE id = ?",
                                         (body.get("candidate_id"),)).fetchone()
                if not role or not candidate:
                    return self.send_json({"error": "role_id and candidate_id must exist"}, 400)

                tracer = Tracer()
                try:
                    with tracer.span("analysis.request",
                                     role_id=role["id"], candidate_id=candidate["id"]) as root:
                        with tracer.span("guardrails.scan") as guardrail_span:
                            guardrail_scan = scan_documents(
                                role["description"], candidate["cv_text"])
                            guardrail_span.set(
                                injection_sentences=guardrail_scan["injection_sentences"],
                                protected_requirement_flags=sorted(
                                    guardrail_scan["protected_requirement_flags"]),
                                pii_in_cv=sum(guardrail_scan["pii_in_cv"].values()),
                                pii_in_job_description=sum(
                                    guardrail_scan["pii_in_job_description"].values()))
                        with tracer.span("engine.analyse") as engine_span:
                            result = analyse(role["description"], candidate["cv_text"])
                            engine_span.set(engine=result["engine"], model=result["model"],
                                            input_chars=result["input_chars"],
                                            output_chars=result["output_chars"],
                                            estimated_tokens=result["estimated_tokens"],
                                            estimated_cost_usd=result["estimated_cost_usd"])
                        items = result["items"]
                        summary = summarise(items)

                        with tracer.span("evidence.verify") as quality_span:
                            quotes = [(i["jd_evidence"], role["description"]) for i in items if i["jd_evidence"]]
                            quotes += [(i["cv_evidence"], candidate["cv_text"]) for i in items if i["cv_evidence"]]
                            verified = sum(1 for q, src in quotes if quote_is_verbatim(q, src))
                            quote_rate = verified / len(quotes) if quotes else 1.0
                            unsupported = sum(
                                1 for i in items if i["verdict"] in ("met", "partial")
                                and not (i["cv_evidence"] and quote_is_verbatim(i["cv_evidence"], candidate["cv_text"])))
                            mean_confidence = (sum(i["confidence"] for i in items) / len(items)
                                               if items else 0)
                            review_rate = (sum(1 for i in items if i["needs_review"]) / len(items)
                                           if items else 0)
                            verdict_counts = {v: sum(1 for i in items if i["verdict"] == v)
                                              for v in ("met", "partial", "gap", "uncertain")}
                            quality_span.set(items=len(items), verdicts=verdict_counts,
                                             mean_confidence=round(mean_confidence, 4),
                                             review_rate=round(review_rate, 4),
                                             quotes_checked=len(quotes),
                                             quote_verification_rate=round(quote_rate, 4),
                                             unsupported_claims=unsupported)

                        with tracer.span("persistence.write"):
                            cur = conn.execute(
                                """INSERT INTO analyses (role_id, candidate_id, score, summary,
                                   strengths, gaps, probes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                                (role["id"], candidate["id"], score_items(items), summary["summary"],
                                 json.dumps(summary["strengths"]), json.dumps(summary["gaps"]),
                                 json.dumps(summary["probes"]), db.now()))
                            analysis_id = cur.lastrowid
                            conn.executemany(
                                """INSERT INTO analysis_items (analysis_id, skill, category, requirement,
                                   verdict, confidence, jd_evidence, cv_evidence, explanation, needs_review)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                [(analysis_id, i["skill"], i["category"], i["requirement"], i["verdict"],
                                  i["confidence"], i["jd_evidence"], i["cv_evidence"], i["explanation"],
                                  1 if i["needs_review"] else 0) for i in items])
                            engine_ms = next(sp.duration_ms for sp in tracer.spans
                                             if sp.name == "engine.analyse")
                            conn.execute(
                                """INSERT INTO ai_runs (analysis_id, engine, model, duration_ms,
                                   mean_confidence, input_chars, output_chars, estimated_tokens,
                                   estimated_cost_usd, created_at, trace_id)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (analysis_id, result["engine"], result["model"], round(engine_ms),
                                 mean_confidence, result["input_chars"], result["output_chars"],
                                 result["estimated_tokens"], result["estimated_cost_usd"],
                                 db.now(), tracer.trace_id))
                        root.set(analysis_id=analysis_id, engine=result["engine"],
                                 score=score_items(items))
                    # Root span is finished; evaluate alerts on the full trace.
                    alerts = guardrail_alerts(guardrail_scan) + evaluate_alerts({
                        "duration_ms": tracer.root.duration_ms,
                        "mean_confidence": mean_confidence,
                        "estimated_cost_usd": result["estimated_cost_usd"],
                        "review_rate": review_rate,
                        "quote_verification_rate": quote_rate,
                        "unsupported_claims": unsupported,
                        "engine": result["engine"],
                    })
                    db.save_trace(conn, tracer, analysis_id)
                    db.save_alerts(conn, alerts, tracer.trace_id, analysis_id)
                    conn.commit()
                except Exception as exc:  # trace + alert the failure, then report it
                    conn.rollback()
                    alerts = [error_alert(exc)]
                    try:
                        db.save_trace(conn, tracer, None)
                        db.save_alerts(conn, alerts, tracer.trace_id, None)
                        conn.commit()
                    except Exception:
                        conn.rollback()
                    tracer.emit_log()
                    send_webhook(alerts, tracer.trace_id, None)
                    return self.send_json(
                        {"error": "analysis failed", "trace_id": tracer.trace_id}, 502)
                tracer.emit_log()
                send_webhook(alerts, tracer.trace_id, analysis_id)
                analysis = db.get_analysis(conn, analysis_id)
                analysis["trace_id"] = tracer.trace_id
                analysis["alerts"] = alerts
                analysis["guardrails"] = guardrail_scan
                return self.send_json(analysis, 201)

            if path == "/api/feedback":
                rating = body.get("rating")
                if rating not in (1, 2, 3, 4, 5):
                    return self.send_json(
                        {"error": "rating must be an integer from 1 to 5"}, 400)
                analysis_id = body.get("analysis_id")
                if analysis_id is not None and not conn.execute(
                        "SELECT 1 FROM analyses WHERE id = ?",
                        (analysis_id,)).fetchone():
                    return self.send_json({"error": "analysis_id must exist"}, 400)
                cur = conn.execute(
                    """INSERT INTO feedback (analysis_id, rating, usefulness,
                       comment, reviewer_role, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (analysis_id, rating,
                     str(body.get("usefulness", "")).strip()[:200] or None,
                     str(body.get("comment", "")).strip()[:2000] or None,
                     str(body.get("reviewer_role", "")).strip()[:100] or None,
                     db.now()))
                conn.commit()
                return self.send_json({"id": cur.lastrowid, "saved": True}, 201)

            if path.startswith("/api/items/") and path.endswith("/review"):
                item_id = int(path.removeprefix("/api/items/").removesuffix("/review"))
                decision = body.get("decision")
                if decision not in ("confirm", "override"):
                    return self.send_json({"error": "decision must be confirm or override"}, 400)
                verdict = body.get("verdict")
                if decision == "override" and verdict not in ("met", "partial", "gap", "uncertain"):
                    return self.send_json({"error": "override needs a valid verdict"}, 400)
                conn.execute(
                    """UPDATE analysis_items SET review_status = ?, reviewer_verdict = ?,
                       reviewer_note = ? WHERE id = ?""",
                    ("confirmed" if decision == "confirm" else "overridden",
                     verdict if decision == "override" else None,
                     body.get("note", "").strip() or None, item_id))
                conn.commit()
                return self.send_json({"ok": True})

            return self.send_json({"error": "not found"}, 404)
        except (ValueError, json.JSONDecodeError) as exc:
            return self.send_json({"error": str(exc)}, 400)
        finally:
            conn.close()

    def do_DELETE(self):
        if not self.require_auth():
            return
        path = urlparse(self.path).path
        conn = db.connect()
        try:
            for prefix, table in (("/api/roles/", "roles"),
                                  ("/api/candidates/", "candidates"),
                                  ("/api/analyses/", "analyses")):
                if path.startswith(prefix):
                    conn.execute(f"DELETE FROM {table} WHERE id = ?",
                                 (int(path.removeprefix(prefix)),))
                    conn.commit()
                    return self.send_json({"ok": True})
            return self.send_json({"error": "not found"}, 404)
        except ValueError as exc:
            return self.send_json({"error": str(exc)}, 400)
        finally:
            conn.close()

    def serve_static(self, path: str):
        relative = "index.html" if path in ("/", "") else path.lstrip("/")
        file_path = (STATIC_DIR / relative).resolve()
        if STATIC_DIR.resolve() not in file_path.parents or not file_path.is_file():
            return self.send_json({"error": "not found"}, 404)
        body = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", CONTENT_TYPES.get(file_path.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_security_headers()
        self.end_headers()
        self.wfile.write(body)


def main():
    # HOST=127.0.0.1 is recommended on a server, so only the reverse proxy
    # (which provides HTTPS and authentication) can reach the app.
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    db.connect().close()  # create schema up front
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Recruitment Skills Analysis v{__version__} running at http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
