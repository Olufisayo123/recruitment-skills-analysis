"""Deployment hardening and reviewer-feedback tests."""
import base64
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

os.environ["OBSERVABILITY_LOG"] = "0"

from recruitment import db, server


class DeploymentTests(unittest.TestCase):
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

    def call(self, method, path, payload=None, auth=None):
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = "Basic " + base64.b64encode(
                auth.encode()).decode()
        request = urllib.request.Request(
            self.base + path, method=method, headers=headers,
            data=json.dumps(payload).encode() if payload is not None else None)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, dict(response.headers), json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), json.loads(exc.read() or b"{}")

    def test_health_endpoint_and_security_headers(self):
        status, headers, body = self.call("GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")

    def test_basic_auth_when_password_set(self):
        with mock.patch.dict(os.environ, {"APP_PASSWORD": "long-random-password"}):
            status, headers, _ = self.call("GET", "/api/roles")
            self.assertEqual(status, 401)
            self.assertIn("Basic", headers.get("WWW-Authenticate", ""))

            status, _, _ = self.call("GET", "/api/roles", auth="admin:wrong")
            self.assertEqual(status, 401)

            status, _, _ = self.call(
                "GET", "/api/roles", auth="admin:long-random-password")
            self.assertEqual(status, 200)

            # Health checks stay public for load balancers.
            status, _, body = self.call("GET", "/healthz")
            self.assertEqual(status, 200)
            self.assertTrue(body["auth_enabled"])

    def test_feedback_capture_and_monitor_summary(self):
        _, _, role = self.call("POST", "/api/roles", {
            "title": "Analyst", "description": "Python is required."})
        _, _, candidate = self.call("POST", "/api/candidates", {
            "name": "Test", "cv_text": "Built Python tools for 3 years."})
        _, _, analysis = self.call("POST", "/api/analyses", {
            "role_id": role["id"], "candidate_id": candidate["id"]})

        status, _, body = self.call("POST", "/api/feedback", {
            "analysis_id": analysis["id"], "rating": 9})
        self.assertEqual(status, 400)

        status, _, body = self.call("POST", "/api/feedback", {
            "analysis_id": analysis["id"], "rating": 5,
            "reviewer_role": "recruiter", "comment": "Evidence was convincing."})
        self.assertEqual(status, 201)
        self.assertTrue(body["saved"])

        status, _, feedback = self.call("GET", "/api/feedback")
        self.assertEqual(status, 200)
        self.assertTrue(any(f["rating"] == 5 for f in feedback))

        status, _, monitor = self.call("GET", "/api/monitor")
        self.assertGreaterEqual(monitor["feedback_count"], 1)
        self.assertIsNotNone(monitor["feedback_avg_rating"])


if __name__ == "__main__":
    unittest.main()
