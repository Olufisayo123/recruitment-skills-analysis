"""Tracing and alerting for AI analysis runs.

Every analysis gets a trace: a tree of timed spans (engine call, evidence
verification, persistence, alert evaluation) with quality attributes such as
verdict counts, quote-verification rate, review rate, tokens and cost.
Spans and alerts are persisted in SQLite, emitted as one structured JSON log
line per trace, and optionally posted to a webhook.

Privacy rule: span attributes and logs carry counts, timings, engine/model
names and ids only — never document text, candidate names or evidence quotes.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass
class Span:
    trace_id: str
    span_id: str
    parent_span_id: str | None
    name: str
    started_at: str
    _started_perf: float = field(repr=False)
    ended_at: str | None = None
    duration_ms: float | None = None
    status: str = "ok"
    error_type: str | None = None
    attributes: dict = field(default_factory=dict)

    def set(self, **attributes) -> None:
        self.attributes.update(attributes)

    def finish(self, exc: BaseException | None = None) -> None:
        self.ended_at = _now_iso()
        self.duration_ms = round((time.perf_counter() - self._started_perf) * 1000, 2)
        if exc is not None:
            self.status = "error"
            self.error_type = exc.__class__.__name__

    def to_dict(self) -> dict:
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "name": self.name,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "error_type": self.error_type,
            "attributes": self.attributes,
        }


class Tracer:
    """Collects the spans of one trace. One Tracer per analysis request."""

    def __init__(self, trace_id: str | None = None):
        self.trace_id = trace_id or uuid.uuid4().hex
        self.spans: list[Span] = []
        self._stack: list[Span] = []

    @contextmanager
    def span(self, name: str, **attributes):
        span = Span(
            trace_id=self.trace_id,
            span_id=uuid.uuid4().hex[:16],
            parent_span_id=self._stack[-1].span_id if self._stack else None,
            name=name,
            started_at=_now_iso(),
            _started_perf=time.perf_counter(),
            attributes=dict(attributes),
        )
        self.spans.append(span)
        self._stack.append(span)
        try:
            yield span
        except BaseException as exc:
            span.finish(exc)
            raise
        else:
            span.finish()
        finally:
            self._stack.pop()

    @property
    def root(self) -> Span | None:
        return self.spans[0] if self.spans else None

    def log_line(self) -> str:
        root = self.root
        return json.dumps({
            "event": "analysis_trace",
            "trace_id": self.trace_id,
            "status": root.status if root else "unknown",
            "duration_ms": root.duration_ms if root else None,
            "spans": [
                {"name": s.name, "duration_ms": s.duration_ms,
                 "status": s.status, "attributes": s.attributes}
                for s in self.spans
            ],
        }, separators=(",", ":"))

    def emit_log(self) -> None:
        if os.environ.get("OBSERVABILITY_LOG", "1") != "0":
            print(self.log_line(), flush=True)


# --------------------------------------------------------------------------
# Alert rules
# --------------------------------------------------------------------------
def alert_thresholds() -> dict:
    """Thresholds are environment-tunable; defaults suit a small deployment."""
    return {
        "max_duration_ms": float(os.environ.get("ALERT_MAX_DURATION_MS", "90000")),
        "min_mean_confidence": float(os.environ.get("ALERT_MIN_MEAN_CONFIDENCE", "0.60")),
        "max_cost_usd_per_run": float(os.environ.get("ALERT_MAX_COST_USD_PER_RUN", "0.50")),
        "max_review_rate": float(os.environ.get("ALERT_MAX_REVIEW_RATE", "0.60")),
        "min_quote_verification_rate": float(
            os.environ.get("ALERT_MIN_QUOTE_VERIFICATION_RATE", "0.98")),
    }


def evaluate_alerts(metrics: dict, thresholds: dict | None = None) -> list[dict]:
    """Apply alert rules to one run's metrics. Returns alert dicts.

    Expected metrics: duration_ms, mean_confidence, estimated_cost_usd,
    review_rate, quote_verification_rate, unsupported_claims, engine.
    """
    limits = thresholds or alert_thresholds()
    alerts: list[dict] = []

    def add(severity, rule, message, value, threshold):
        alerts.append({"severity": severity, "rule": rule, "message": message,
                       "value": value, "threshold": threshold})

    if metrics.get("engine") == "local-fallback":
        add("warning", "llm_fallback",
            "The LLM engine failed and the local fallback produced this report.",
            metrics["engine"], "llm")
    if metrics["duration_ms"] > limits["max_duration_ms"]:
        add("warning", "slow_run",
            f"Analysis took {metrics['duration_ms']:.0f} ms, above the "
            f"{limits['max_duration_ms']:.0f} ms alert threshold.",
            metrics["duration_ms"], limits["max_duration_ms"])
    if metrics["mean_confidence"] < limits["min_mean_confidence"]:
        add("warning", "low_confidence",
            f"Mean verdict confidence {metrics['mean_confidence']:.0%} is below "
            f"the {limits['min_mean_confidence']:.0%} alert threshold.",
            metrics["mean_confidence"], limits["min_mean_confidence"])
    if metrics["estimated_cost_usd"] > limits["max_cost_usd_per_run"]:
        add("warning", "high_cost",
            f"Estimated run cost ${metrics['estimated_cost_usd']:.4f} exceeds "
            f"the ${limits['max_cost_usd_per_run']:.2f} per-run threshold.",
            metrics["estimated_cost_usd"], limits["max_cost_usd_per_run"])
    if metrics["review_rate"] > limits["max_review_rate"]:
        add("warning", "high_review_rate",
            f"{metrics['review_rate']:.0%} of verdicts need human review, above "
            f"the {limits['max_review_rate']:.0%} threshold — check document "
            "quality or model behaviour.",
            metrics["review_rate"], limits["max_review_rate"])
    if metrics["quote_verification_rate"] < limits["min_quote_verification_rate"]:
        add("critical", "unverified_quotes",
            f"Only {metrics['quote_verification_rate']:.0%} of evidence quotes "
            "verified verbatim against the source documents.",
            metrics["quote_verification_rate"],
            limits["min_quote_verification_rate"])
    if metrics.get("unsupported_claims", 0) > 0:
        add("critical", "unsupported_claims",
            f"{metrics['unsupported_claims']} met/partial verdict(s) have no "
            "verifiable CV evidence.",
            metrics["unsupported_claims"], 0)
    return alerts


def error_alert(exc: BaseException) -> dict:
    return {
        "severity": "critical",
        "rule": "analysis_error",
        "message": f"Analysis failed with {exc.__class__.__name__}.",
        "value": exc.__class__.__name__,
        "threshold": None,
    }


def send_webhook(alerts: list[dict], trace_id: str,
                 analysis_id: int | None) -> bool:
    """POST alerts to ALERT_WEBHOOK_URL if configured. Never raises.

    The payload contains alert metadata and ids only — no candidate data.
    """
    url = os.environ.get("ALERT_WEBHOOK_URL", "").strip()
    if not url or not alerts:
        return False
    payload = json.dumps({
        "event": "recruitment_skills_analysis_alerts",
        "trace_id": trace_id,
        "analysis_id": analysis_id,
        "alerts": alerts,
    }).encode()
    request = urllib.request.Request(
        url, data=payload,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            return 200 <= response.status < 300
    except (urllib.error.URLError, TimeoutError, OSError):
        return False
