import importlib.util
import os
from pathlib import Path
import tempfile
from threading import Event, Thread
import unittest
from unittest.mock import patch

HAS_API = all(importlib.util.find_spec(dependency) is not None
              for dependency in ("fastapi", "pydantic", "httpx"))

if HAS_API:
    from fastapi.testclient import TestClient
    from src.api import create_app

from src.risk_analysis import run_stress_test

SETTINGS = {"episodes": 5, "bootstrap_samples": 10, "seed": 123}


@unittest.skipUnless(HAS_API or os.getenv("REQUIRE_API") == "1", "Optional API dependencies unavailable")
class ApiTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(HAS_API, "CI requires API dependencies")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "experiments.sqlite3"

    def test_create_persist_query_and_duplicate(self):
        with TestClient(create_app(self.path)) as client:
            self.assertEqual(client.get("/api/v1/health").json()["status"], "ok")
            self.assertEqual(client.get("/api/v1/runs").json(), [])
            first = client.post("/api/v1/risk-runs", json=SETTINGS)
            self.assertEqual(first.status_code, 200, first.text)
            data = first.json()
            run_id = data["run_id"]
            self.assertEqual(data["report"], run_stress_test(**SETTINGS))
            self.assertEqual(client.post("/api/v1/risk-runs", json=SETTINGS).json(), data)
            self.assertEqual(len(client.get("/api/v1/runs?kind=risk").json()), 1)
            self.assertEqual(client.get("/api/v1/runs?kind=training").json(), [])
            self.assertEqual(client.get(f"/api/v1/runs/{run_id}").json(), data)
            metrics = client.get(f"/api/v1/runs/{run_id}/metrics?scenario=combined_stress")
            self.assertEqual(metrics.status_code, 200)
            self.assertEqual(len(metrics.json()), 3)
        # Fresh application, same SQLite storage.
        with TestClient(create_app(self.path)) as client:
            self.assertEqual(client.get(f"/api/v1/runs/{run_id}").json(), data)

    def test_request_validation_and_missing_resources(self):
        with TestClient(create_app(self.path)) as client:
            for invalid in ({"episodes": 501}, {"bootstrap_samples": 501}, {"seed": -1},
                            {"service_target": 1.1}, {"workers": 2}, {"workers": 99},
                            {"episodes": True}, {"episodes": "5"}, {"kernel": "/tmp/no"}):
                self.assertEqual(client.post("/api/v1/risk-runs", json=invalid).status_code,
                                 422, invalid)
            self.assertEqual(client.get("/api/v1/runs?limit=101").status_code, 422)
            self.assertEqual(client.get("/api/v1/runs/not-a-sha").status_code, 422)
            self.assertEqual(client.get("/api/v1/runs/" + "0"*64).status_code, 404)
            res = client.post("/api/v1/risk-runs", json=SETTINGS).json()
            self.assertEqual(client.get("/api/v1/runs/" + res["run_id"] +
                                        "/metrics?scenario=missing").status_code, 404)

    def test_native_unconfigured_and_internal_failure_redacted(self):
        with TestClient(create_app(self.path)) as client:
            self.assertEqual(client.post("/api/v1/risk-runs", json={
                **SETTINGS, "backend": "rust"}).status_code, 503)
            with patch("src.api.run_stress_test", side_effect=OSError("private path")):
                failure = client.post("/api/v1/risk-runs", json=SETTINGS)
            self.assertEqual(failure.status_code, 503)
            self.assertNotIn("private path", failure.text)
            self.assertEqual(client.post("/api/v1/risk-runs", json=SETTINGS).status_code, 200)

    def test_concurrent_simulation_is_rejected(self):
        entered, release = Event(), Event()
        responses = []

        def delayed(**kwargs):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization failed")
            return run_stress_test(**kwargs)

        with TestClient(create_app(self.path)) as client, patch("src.api.run_stress_test", delayed):
            thread = Thread(target=lambda: responses.append(
                client.post("/api/v1/risk-runs", json=SETTINGS)))
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(client.post("/api/v1/risk-runs", json=SETTINGS).status_code, 429)
            finally:
                release.set()
                thread.join(6)
            self.assertFalse(thread.is_alive())
            self.assertEqual(responses[0].status_code, 200)

    def test_native_api_parity(self):
        path = os.getenv("INVENTORY_KERNEL")
        if not path:
            if os.getenv("REQUIRE_INTEGRATIONS") == "1":
                self.fail("INVENTORY_KERNEL missing for API integration")
            self.skipTest("Native Rust executable unavailable")
        with TestClient(create_app(self.path, kernel=Path(path))) as client:
            self.assertTrue(client.get("/api/v1/health").json()["native_backend"])
            response = client.post("/api/v1/risk-runs", json={
                **SETTINGS, "backend": "rust", "workers": 4})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["report"]["scenarios"],
                             run_stress_test(**SETTINGS)["scenarios"])


if __name__ == "__main__":
    unittest.main()
