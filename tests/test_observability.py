"""Tracing and alerting tests, including server integration."""
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

os.environ["OBSERVABILITY_LOG"] = "0"

from recruitment import db, server
from recruitment.observability import Tracer, evaluate_alerts, send_webhook

GOOD_METRICS = {
    "duration_ms": 500, "mean_confidence": 0.85, "estimated_cost_usd": 0.01,
    "review_rate": 0.25, "quote_verification_rate": 1.0,
    "unsupported_claims": 0, "engine": "llm",
}


class TracerTests(unittest.TestCase):
    def test_span_tree_timing_and_attributes(self):
        tracer = Tracer()
        with tracer.span("root") as root:
            with tracer.span("child", items=3):
                pass
            root.set(score=80)
        self.assertEqual([s.name for s in tracer.spans], ["root", "child"])
        self.assertEqual(tracer.spans[1].parent_span_id, tracer.spans[0].span_id)
        self.assertTrue(all(s.duration_ms is not None for s in tracer.spans))
        self.assertTrue(all(s.status == "ok" for s in tracer.spans))
        log = json.loads(tracer.log_line())
        self.assertEqual(log["trace_id"], tracer.trace_id)
        self.assertEqual(log["spans"][0]["attributes"]["score"], 80)

    def test_error_span_records_type_not_message(self):
        tracer = Tracer()
        with self.assertRaises(RuntimeError):
            with tracer.span("root"):
                raise RuntimeError("candidate secret text")
        span = tracer.spans[0]
        self.assertEqual(span.status, "error")
        self.assertEqual(span.error_type, "RuntimeError")
        self.assertNotIn("secret", tracer.log_line())


class AlertRuleTests(unittest.TestCase):
    def rules(self, **overrides):
        return {a["rule"] for a in evaluate_alerts({**GOOD_METRICS, **overrides})}

    def test_healthy_run_raises_no_alerts(self):
        self.assertEqual(evaluate_alerts(GOOD_METRICS), [])

    def test_each_rule_fires(self):
        self.assertIn("llm_fallback", self.rules(engine="local-fallback"))
        self.assertIn("slow_run", self.rules(duration_ms=120_000))
        self.assertIn("low_confidence", self.rules(mean_confidence=0.4))
        self.assertIn("high_cost", self.rules(estimated_cost_usd=2.0))
        self.assertIn("high_review_rate", self.rules(review_rate=0.9))
        self.assertIn("unverified_quotes", self.rules(quote_verification_rate=0.5))
        self.assertIn("unsupported_claims", self.rules(unsupported_claims=2))

    def test_quality_alerts_are_critical(self):
        alerts = evaluate_alerts({**GOOD_METRICS, "unsupported_claims": 1})
        self.assertEqual(alerts[0]["severity"], "critical")

    def test_webhook_payload_has_no_candidate_data(self):
        captured = {}

        class FakeResponse:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["payload"] = json.loads(request.data)
            return FakeResponse()

        with mock.patch.dict(os.environ, {"ALERT_WEBHOOK_URL": "https://example.com/hook"}), \
                mock.patch("recruitment.observability.urllib.request.urlopen", fake_urlopen):
            sent = send_webhook(
                [{"severity": "warning", "rule": "slow_run", "message": "slow",
                  "value": 1, "threshold": 0}], "trace123", 7)
        self.assertTrue(sent)
        self.assertEqual(captured["payload"]["trace_id"], "trace123")
        self.assertNotIn("candidate", json.dumps(captured["payload"]).lower())

    def test_webhook_failure_never_raises(self):
        with mock.patch.dict(os.environ, {"ALERT_WEBHOOK_URL": "https://example.com/hook"}), \
                mock.patch("recruitment.observability.urllib.request.urlopen",
                           side_effect=OSError("down")):
            self.assertFalse(send_webhook(
                [{"severity": "warning", "rule": "x", "message": "y"}], "t", None))


class ServerObservabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.old_path = db.DB_PATH
        db.DB_PATH = os.path.join(cls.tmp.name, "test.db")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        db.DB_PATH = cls.old_path
        cls.tmp.cleanup()

    def call(self, method, path, payload=None):
        request = urllib.request.Request(
            self.base + path, method=method,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def make_role_candidate(self):
        _, role = self.call("POST", "/api/roles", {
            "title": "Analyst",
            "description": "Python is required. SQL is required."})
        _, candidate = self.call("POST", "/api/candidates", {
            "name": "Test Candidate",
            "cv_text": "Built Python pipelines for 3 years. Wrote SQL daily for 4 years."})
        return role["id"], candidate["id"]

    def test_analysis_is_traced_and_monitored(self):
        role_id, candidate_id = self.make_role_candidate()
        status, analysis = self.call("POST", "/api/analyses",
                                     {"role_id": role_id, "candidate_id": candidate_id})
        self.assertEqual(status, 201)
        self.assertTrue(analysis["trace_id"])
        self.assertEqual(analysis["alerts"], [])

        status, trace = self.call("GET", f"/api/traces/{analysis['trace_id']}")
        self.assertEqual(status, 200)
        self.assertEqual([s["name"] for s in trace["spans"]],
                         ["analysis.request", "guardrails.scan", "engine.analyse",
                          "evidence.verify", "persistence.write"])
        quality = trace["spans"][3]["attributes"]
        self.assertEqual(quality["quote_verification_rate"], 1.0)
        self.assertEqual(quality["unsupported_claims"], 0)

        status, monitor = self.call("GET", "/api/monitor")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(monitor["runs"], 1)
        self.assertIn("p95_duration_ms", monitor)
        self.assertIn("alert_thresholds", monitor)
        self.assertEqual(monitor["recent_runs"][0]["trace_id"], analysis["trace_id"])

    def test_fallback_and_slow_alerts_are_persisted(self):
        role_id, candidate_id = self.make_role_candidate()
        real_analyse = server.analyse

        def fallback(jd, cv):
            result = real_analyse(jd, cv)
            result["engine"] = "local-fallback"
            return result

        with mock.patch.object(server, "analyse", fallback), \
                mock.patch.dict(os.environ, {"ALERT_MAX_DURATION_MS": "0"}):
            status, analysis = self.call(
                "POST", "/api/analyses",
                {"role_id": role_id, "candidate_id": candidate_id})
        self.assertEqual(status, 201)
        rules = {a["rule"] for a in analysis["alerts"]}
        self.assertIn("llm_fallback", rules)
        self.assertIn("slow_run", rules)

        status, alerts = self.call("GET", "/api/alerts")
        self.assertEqual(status, 200)
        self.assertTrue(any(a["trace_id"] == analysis["trace_id"] for a in alerts))

    def test_analysis_error_is_traced_alerted_and_reported(self):
        role_id, candidate_id = self.make_role_candidate()
        with mock.patch.object(server, "analyse",
                               side_effect=RuntimeError("boom")):
            status, body = self.call(
                "POST", "/api/analyses",
                {"role_id": role_id, "candidate_id": candidate_id})
        self.assertEqual(status, 502)
        self.assertTrue(body["trace_id"])

        status, trace = self.call("GET", f"/api/traces/{body['trace_id']}")
        self.assertEqual(status, 200)
        self.assertEqual(trace["spans"][0]["status"], "error")
        self.assertEqual(trace["alerts"][0]["rule"], "analysis_error")
        self.assertEqual(trace["alerts"][0]["severity"], "critical")


if __name__ == "__main__":
    unittest.main()
