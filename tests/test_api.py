import asyncio
import importlib.util
import json
import os
import sys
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
from src.inventory import Config
from src.policy_optimization import optimize_targets
from src.portfolio_optimization import from_json
from src.network_optimization import from_json as network_from_json
from src.stock_transfers import from_json as transfers_from_json
from src.echelon_planning import from_json as echelon_from_json
from src.echelon_disruption import from_json as disruption_from_json
from src.recovery_optimization import from_json as recovery_from_json
from src.procurement import from_json as procurement_from_json
from src.replenishment_planning import plan_replenishment
from src.budget_policy_eval import from_json as budget_policy_from_json

PORTFOLIO = {
    "skus": [{"sku_id": "A", "targets": [10, 20, 30], "service_target": 0.1},
             {"sku_id": "B", "targets": [10, 20, 30], "service_target": 0.1,
              "space_per_unit": 2}],
    "capacity": 90, "episodes": 3,
}

NETWORK = {
    "warehouses": [{"warehouse_id": "North", "capacity": 30, "skus": [PORTFOLIO["skus"][0]]},
                   {"warehouse_id": "South", "capacity": 30, "skus": [PORTFOLIO["skus"][0]]}],
    "capacity": 50, "episodes": 3,
}

TRANSFERS = {
    "sites": [{"warehouse_id": "A", "stock": 10, "target": 5, "shortage_cost_cents": 1},
              {"warehouse_id": "B", "stock": 0, "target": 5, "shortage_cost_cents": 100}],
    "lanes": [{"origin": "A", "destination": "B", "capacity": 5, "unit_cost_cents": 10}],
}

ECHELON = {
    "depot": {"initial_stock": 20, "lead_time": 2, "max_order": 30,
              "holding_cents": 1, "purchase_cents": 8, "shipment_cents": 2},
    "retailers": [{"retailer_id": "North", "initial_stock": 10, "target": 20,
                   "max_demand": 8, "lead_time": 2, "holding_cents": 3,
                   "shortage_cents": 80, "service_target": 0.1},
                  {"retailer_id": "South", "initial_stock": 8, "target": 16,
                   "max_demand": 6, "lead_time": 1, "holding_cents": 3,
                   "shortage_cents": 90, "service_target": 0.1}],
    "targets": [0, 10, 20], "episodes": 3,
}

DISRUPTION = {
    "depot": ECHELON["depot"], "retailers": ECHELON["retailers"], "target": 15,
    "outage_start": 8, "outage_duration": 6, "outage_cap": 0, "episodes": 3,
}

RECOVERY = {**DISRUPTION, "boosts": [5, 10], "recovery_periods": [2, 4]}

PROCUREMENT = json.loads((Path(__file__).resolve().parents[1] / "examples/procurement.json").read_text())
PROCUREMENT_JSON_ERROR = {"detail": [{"loc": ["body"],
                                      "msg": "Invalid or ambiguous procurement JSON.",
                                      "type": "json_invalid"}]}

REPLENISHMENT = json.loads((Path(__file__).resolve().parents[1] / "examples/replenishment.json").read_text())
REPLENISHMENT_CSV = (Path(__file__).resolve().parents[1] / "examples/demand-seasonal.csv").read_text()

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

    def test_replenishment_api_matches_core_and_no_persistence(self):
        with TestClient(create_app(self.path)) as client:
            for config in (REPLENISHMENT, {**REPLENISHMENT, "on_hand_units": 200},
                           {**REPLENISHMENT, "deadline_days": 0}):
                response = client.post("/api/v1/replenishment-plan",
                                       json={"csv_text": REPLENISHMENT_CSV, "config": config})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), {"report": plan_replenishment(REPLENISHMENT_CSV, config)})
            self.assertEqual(client.get("/api/v1/runs").json(), [])

    def test_replenishment_api_rejects_invalid_and_redacts(self):
        payload = {"csv_text": REPLENISHMENT_CSV, "config": REPLENISHMENT}
        invalid = [
            {"csv_text": "PRIVATE MARKER"}, {"csv_text": "é" * 5001},
            {"csv_text": "a" * 10001},
            {"csv_text": "date,warehouse_id,sku_id,demand_units\n2026-01-01,North,Widget-A,2\n"},
            {"config": {**REPLENISHMENT, "warehouse_id": "Absent"}},
            {"config": {**REPLENISHMENT, "model": "PRIVATE MARKER"}},
            {"config": {**REPLENISHMENT, "confirmed_inbound_units": True}},
            {"config": {**REPLENISHMENT, "deadline_days": 8}},
            {"config": {**REPLENISHMENT, "buffer_units": 2001}},
            {"config": {**REPLENISHMENT, "suppliers": []}},
            {"config": {**REPLENISHMENT, "suppliers": [{**REPLENISHMENT["suppliers"][0], "capacity": 2001}]}},
            {"config": {**REPLENISHMENT, "extra": "PRIVATE MARKER"}},
        ]
        with TestClient(create_app(self.path)) as client:
            for update in invalid:
                # Explicit UTF-8 encoding keeps the multibyte CSV case under
                # the encoded body limit across supported HTTPX versions.
                body = json.dumps({**payload, **update}, ensure_ascii=False).encode("utf-8")
                self.assertLessEqual(len(body), 16 * 1024)
                response = client.post("/api/v1/replenishment-plan", content=body,
                                       headers={"Content-Type": "application/json"})
                self.assertEqual(response.status_code, 422, response.text)
                self.assertNotIn("PRIVATE MARKER", response.text)
            with patch("src.api.plan_replenishment", side_effect=RuntimeError("private path")):
                response = client.post("/api/v1/replenishment-plan", json=payload)
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("private path", response.text)
            self.assertEqual(client.post("/api/v1/replenishment-plan", json=payload).status_code, 200)

    def test_replenishment_rejects_duplicate_and_malformed_raw_json(self):
        raw = json.dumps({"csv_text": REPLENISHMENT_CSV, "config": REPLENISHMENT})
        variants = [
            raw.replace('"csv_text":', '"csv_text": "PRIVATE MARKER", "csv_text":', 1),
            raw.replace('"config":', '"config": {}, "config":', 1),
            raw.replace('"capacity": 60', '"capacity": 0, "capacity": 60', 1),
            raw.replace('"buffer_units": 15', r'"buffer_units": 0, "buffer_\u0075nits": 15', 1),
            '{"csv_text": "PRIVATE MARKER",',
        ]
        expected = {"detail": [{"loc": ["body"], "msg": "Invalid or ambiguous replenishment JSON.",
                                "type": "json_invalid"}]}
        with TestClient(create_app(self.path)) as client:
            with patch("src.api.plan_replenishment") as plan:
                for body in variants:
                    self.assertNotEqual(body, raw)
                    response = client.post("/api/v1/replenishment-plan", content=body,
                                           headers={"Content-Type": "application/json"})
                    self.assertEqual(response.status_code, 422, response.text)
                    self.assertEqual(response.json(), expected)
                    self.assertNotIn("PRIVATE MARKER", response.text)
                plan.assert_not_called()
            self.assertEqual(client.post("/api/v1/replenishment-plan", content=raw,
                                         headers={"Content-Type": "application/json"}).status_code, 200)
            schema = client.get("/openapi.json").json()
            body_schema = schema["paths"]["/api/v1/replenishment-plan"]["post"]["requestBody"]["content"]
            self.assertEqual(body_schema["application/json"]["schema"]["$ref"],
                             "#/components/schemas/ReplenishmentRequest")

    def test_replenishment_encoded_body_limit(self):
        raw = json.dumps({"csv_text": REPLENISHMENT_CSV, "config": REPLENISHMENT}).encode()
        limit = 16 * 1024
        at_limit = raw + b" " * (limit - len(raw))
        oversized = at_limit + b" "
        headers = {"Content-Type": "application/json"}
        with TestClient(create_app(self.path)) as client:
            self.assertEqual(client.post("/api/v1/replenishment-plan", content=at_limit,
                                         headers=headers).status_code, 200)
            with patch("src.api.plan_replenishment") as plan:
                for body in (oversized, iter((oversized[:8192], oversized[8192:]))):
                    response = client.post("/api/v1/replenishment-plan", content=body, headers=headers)
                    self.assertEqual(response.status_code, 413, response.text)
                    self.assertEqual(response.json(), {"detail": "Request body exceeds 16 KiB."})
                plan.assert_not_called()
            self.assertEqual(client.post("/api/v1/replenishment-plan", content=raw,
                                         headers=headers).status_code, 200)

    def test_replenishment_stops_reading_oversized_asgi_stream(self):
        # Exercise separate ASGI messages rather than a test client that may
        # coalesce streamed content into one receive message.
        messages = iter((
            {"type": "http.request", "body": b" " * 8192, "more_body": True},
            {"type": "http.request", "body": b" " * 8193, "more_body": True},
        ))
        received = []
        sent = []

        async def receive():
            message = next(messages)
            received.append(message)
            return message

        async def send(message):
            sent.append(message)

        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                 "method": "POST", "scheme": "http", "path": "/api/v1/replenishment-plan",
                 "root_path": "", "query_string": b"", "headers": [(b"content-type", b"application/json")],
                 "client": ("127.0.0.1", 12345), "server": ("127.0.0.1", 8000)}
        with patch("src.api.plan_replenishment") as plan:
            asyncio.run(create_app(self.path)(scope, receive, send))
            plan.assert_not_called()
        self.assertEqual(len(received), 2)
        self.assertEqual(sent[0]["status"], 413)
        self.assertEqual(json.loads(sent[1]["body"]), {"detail": "Request body exceeds 16 KiB."})

    def test_replenishment_shares_simulation_lock(self):
        entered, release = Event(), Event()
        responses = []
        payload = {"csv_text": REPLENISHMENT_CSV, "config": REPLENISHMENT}

        def delayed(csv_text, config):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization failed")
            return plan_replenishment(csv_text, config)

        with TestClient(create_app(self.path)) as client, patch("src.api.plan_replenishment", delayed):
            thread = Thread(target=lambda: responses.append(client.post("/api/v1/replenishment-plan", json=payload)))
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(client.post("/api/v1/procurement-optimize", json=PROCUREMENT).status_code, 429)
                self.assertEqual(client.post("/api/v1/demand-forecast", json={"csv_text": REPLENISHMENT_CSV}).status_code, 429)
                self.assertEqual(client.post("/api/v1/replenishment-plan", json=payload).status_code, 429)
            finally:
                release.set()
                thread.join(6)
            self.assertFalse(thread.is_alive())
            self.assertEqual(responses[0].status_code, 200)

    def test_procurement_matches_core_and_does_not_persist(self):
        with TestClient(create_app(self.path)) as client:
            for config in (PROCUREMENT, {**PROCUREMENT, "deadline_days": 0},
                           {**PROCUREMENT, "required_units": 0}):
                response = client.post("/api/v1/procurement-optimize", json=config)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), {"report": procurement_from_json(config)})
            self.assertEqual(client.get("/api/v1/runs").json(), [])

    def test_procurement_rejects_duplicate_raw_json_keys(self):
        raw = json.dumps(PROCUREMENT)
        duplicates = [
            raw.replace('"required_units": 100', '"required_units": 100, "required_units": 0'),
            raw.replace('"capacity": 60', '"capacity": 60, "capacity": 0'),
            raw.replace('"required_units": 100', r'"required_units": 100, "required_\u0075nits": 0'),
        ]
        with TestClient(create_app(self.path)) as client:
            with patch("src.api.procurement_from_json") as optimize:
                for body in duplicates:
                    self.assertNotEqual(body, raw)
                    response = client.post("/api/v1/procurement-optimize", content=body,
                                           headers={"Content-Type": "application/json"})
                    self.assertEqual(response.status_code, 422, response.text)
                    self.assertEqual(response.json(), PROCUREMENT_JSON_ERROR)
                optimize.assert_not_called()
            response = client.post("/api/v1/procurement-optimize", content=raw,
                                   headers={"Content-Type": "application/json"})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {"report": procurement_from_json(PROCUREMENT)})

    def test_procurement_malformed_body_returns_422_before_model_validation(self):
        raw = json.dumps(PROCUREMENT).encode("utf-8")
        digit_limit = getattr(sys, "get_int_max_str_digits", lambda: 0)()
        invalid_bodies = [
            (b'{"sku_id":"PRIVATE MARKER\xff"}', True),
            (b"[" * 10000 + b"0" + b"]" * 10000, True),
            (raw.replace(b'"required_units": 100', b'"required_units": ' + b"9" * 10000),
             0 < digit_limit < 10000),
            (b'{"sku_id": "PRIVATE MARKER",', True),
        ]
        with TestClient(create_app(self.path)) as client:
            with patch("src.api.procurement_from_json") as optimize:
                for body, raw_rejection in invalid_bodies:
                    with self.subTest(size=len(body)):
                        response = client.post("/api/v1/procurement-optimize", content=body,
                                               headers={"Content-Type": "application/json"})
                        self.assertEqual(response.status_code, 422, response.text)
                        self.assertNotIn("PRIVATE MARKER", response.text)
                        self.assertIsInstance(response.json()["detail"], list)
                        if raw_rejection:
                            self.assertEqual(response.json(), PROCUREMENT_JSON_ERROR)
                optimize.assert_not_called()
            schema = client.get("/openapi.json").json()
            body_schema = schema["paths"]["/api/v1/procurement-optimize"]["post"]["requestBody"]["content"]
            self.assertEqual(body_schema["application/json"]["schema"]["$ref"],
                             "#/components/schemas/ProcurementRequest")
            self.assertEqual(client.post("/api/v1/procurement-optimize", json=PROCUREMENT).status_code, 200)

    def test_procurement_rejects_invalid_and_excessive_work(self):
        supplier = PROCUREMENT["suppliers"][0]
        oversized = [{**supplier, "supplier_id": f"S{i}", "capacity": 2000}
                     for i in range(12)]
        invalid = [
            {"sku_id": "PRIVATE MARKER"}, {"required_units": True},
            {"deadline_days": 366}, {"shortage_cost_cents": -1},
            {"suppliers": []}, {"suppliers": [supplier] * 2},
            {"suppliers": [{**supplier, "capacity": 2001}]},
            {"suppliers": [{**supplier, "lead_time_days": "PRIVATE MARKER"}]},
            {"suppliers": [{**supplier, "extra": "PRIVATE MARKER"}]},
            {"required_units": 2000, "suppliers": oversized},
        ]
        with TestClient(create_app(self.path)) as client:
            for update in invalid:
                response = client.post("/api/v1/procurement-optimize", json={**PROCUREMENT, **update})
                self.assertEqual(response.status_code, 422, response.text)
                self.assertNotIn("PRIVATE MARKER", response.text)
                self.assertIsInstance(response.json()["detail"], list)
                for error in response.json()["detail"]:
                    self.assertEqual(set(error), {"loc", "msg", "type"})
            with patch("src.api.procurement_from_json", side_effect=OSError("private path")):
                with self.assertLogs("src.api", level="ERROR") as logs:
                    response = client.post("/api/v1/procurement-optimize", json=PROCUREMENT)
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("private path", response.text)
                self.assertIsInstance(logs.records[0].exc_info[1], OSError)
                self.assertIn("Procurement optimization failed", logs.records[0].getMessage())
            self.assertEqual(client.post("/api/v1/procurement-optimize", json=PROCUREMENT).status_code, 200)

    def test_procurement_shares_simulation_lock(self):
        entered, release = Event(), Event()
        responses = []

        def delayed(data):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization failed")
            return procurement_from_json(data)

        with TestClient(create_app(self.path)) as client, patch("src.api.procurement_from_json", delayed):
            thread = Thread(target=lambda: responses.append(
                client.post("/api/v1/procurement-optimize", json=PROCUREMENT)))
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(client.post("/api/v1/risk-runs", json=SETTINGS).status_code, 429)
                self.assertEqual(client.post("/api/v1/procurement-optimize", json=PROCUREMENT).status_code, 429)
            finally:
                release.set()
                thread.join(6)
            self.assertFalse(thread.is_alive())
            self.assertEqual(responses[0].status_code, 200)

    def test_demand_forecast_parity_and_no_persistence(self):
        from src.demand_forecast import evaluate_history
        csv_text = (Path(__file__).resolve().parents[1] / "examples/demand-seasonal.csv").read_text()
        with TestClient(create_app(self.path)) as client:
            response = client.post("/api/v1/demand-forecast", json={"csv_text": csv_text})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["report"], evaluate_history(csv_text))
            self.assertEqual(client.get("/api/v1/runs").json(), [])

    def test_demand_forecast_invalid_and_redacted(self):
        valid = "date,warehouse_id,sku_id,demand_units\n2026-01-01,A,X,0\n"
        with TestClient(create_app(self.path)) as client:
            for invalid in ({"csv_text": "PRIVATE_MARKER"},
                            {"csv_text": "é" * 5001}, {"csv_text": "a" * 10001},
                            {"csv_text": valid, "horizon": True}, {"csv_text": valid, "alpha": 0},
                            {"csv_text": valid, "window": 366}, {"csv_text": valid, "path": "PRIVATE_MARKER"}):
                response = client.post("/api/v1/demand-forecast", json=invalid)
                self.assertEqual(response.status_code, 422)
                self.assertNotIn("PRIVATE_MARKER", response.text)
            result = client.post("/api/v1/demand-forecast", json={"csv_text": valid})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["report"]["insufficient_history_count"], 1)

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

    def test_optimization_matches_core_and_does_not_persist(self):
        payload = {"targets": [20, 0, 10, 30], "episodes": 5,
                   "tuning_seed": 123, "test_seed": 456, "service_target": .8,
                   "config": {"max_demand": 6, "supplier_fill_prob": .7}}
        config = Config(**payload["config"])
        expected = optimize_targets(config, **{k: v for k, v in payload.items() if k != "config"})
        with TestClient(create_app(self.path)) as client:
            response = client.post("/api/v1/optimize", json=payload)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {"report": expected})
            self.assertEqual(client.get("/api/v1/runs").json(), [])
            default_payload = {"targets": [10], "episodes": 2}
            response = client.post("/api/v1/optimize", json=default_payload)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["report"],
                             optimize_targets(Config(), **default_payload))
            no_demand = client.post("/api/v1/optimize", json={
                "targets": [0, 10], "episodes": 2, "config": {"max_demand": 0}}).json()["report"]
            self.assertIsNone(no_demand["selected_tuning"])
            self.assertEqual(no_demand["pareto_frontier_tuning"], [])

    def test_optimization_rejects_bad_requests_and_redacts_errors(self):
        base = {"targets": [0, 10], "episodes": 2}
        with TestClient(create_app(self.path)) as client:
            invalid = [
                {"targets": []}, {"targets": [1, 1]}, {"targets": [True]},
                {"targets": ["10"]}, {"targets": list(range(101))}, {"targets": [-1]},
                {"episodes": 501}, {"episodes": True}, {"service_target": 1.1},
                {"tuning_seed": 10, "test_seed": 11}, {"test_seed": -1},
                {"config": {"lead_time": 31}}, {"config": {"max_demand": "8"}},
                {"config": {"supplier_fill_prob": True}}, {"config": {"path": "private"}},
                {"config": {"horizon": 1000, "lead_time": 1000}},
                {"backend": "rust"}, {"kernel": "/tmp/no"},
            ]
            for update in invalid:
                with self.subTest(update=update):
                    self.assertEqual(client.post("/api/v1/optimize", json={**base, **update}).status_code, 422)
            with patch("src.api.optimize_targets", side_effect=OSError("private path")):
                response = client.post("/api/v1/optimize", json=base)
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("private path", response.text)
            self.assertEqual(client.post("/api/v1/optimize", json=base).status_code, 200)

    def test_nonfinite_and_malformed_inputs_return_serializable_422(self):
        with TestClient(create_app(self.path), raise_server_exceptions=False) as client:
            cases = (
                ("/api/v1/optimize", '{"targets":[10],"episodes":2,"service_target":NaN}'),
                ("/api/v1/optimize", '{"targets":[10],"episodes":2,"service_target":Infinity}'),
                ("/api/v1/optimize", '{"targets":[10],"episodes":2,"config":{"supplier_fill_prob":1e309}}'),
                ("/api/v1/risk-runs", '{"episodes":2,"service_target":-Infinity}'),
                ("/api/v1/optimize", '{"targets":['),
                ("/api/v1/optimize", '{"targets":["private-input"]}'),
            )
            for endpoint, body in cases:
                with self.subTest(endpoint=endpoint, body=body):
                    response = client.post(endpoint, content=body,
                                           headers={"Content-Type": "application/json"})
                    self.assertEqual(response.status_code, 422, response.text)
                    for error in response.json()["detail"]:
                        self.assertEqual(set(error), {"loc", "msg", "type"})
                    self.assertNotIn("private-input", response.text)
            self.assertEqual(client.post("/api/v1/optimize",
                                         json={"targets": [10], "episodes": 2}).status_code, 200)

    def test_optimization_shares_simulation_lock(self):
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
                response = client.post("/api/v1/optimize", json={"targets": [10], "episodes": 2})
                self.assertEqual(response.status_code, 429)
            finally:
                release.set()
                thread.join(6)
            self.assertFalse(thread.is_alive())
            self.assertEqual(responses[0].status_code, 200)
            self.assertEqual(client.post("/api/v1/optimize",
                                         json={"targets": [10], "episodes": 2}).status_code, 200)

    def test_portfolio_matches_core_and_does_not_persist(self):
        with TestClient(create_app(self.path)) as client:
            response = client.post("/api/v1/portfolio-optimize", json=PORTFOLIO)
            self.assertEqual(response.status_code, 200, response.text)
            expected = from_json(PORTFOLIO)
            self.assertEqual(expected["status"], "feasible")
            self.assertEqual(response.json(), {"report": expected})
            infeasible = client.post("/api/v1/portfolio-optimize",
                                     json={**PORTFOLIO, "capacity": 0})
            self.assertEqual(infeasible.status_code, 200, infeasible.text)
            self.assertEqual(infeasible.json()["report"]["status"], "infeasible")
            self.assertIsNone(infeasible.json()["report"]["allocation"])
            self.assertEqual(client.get("/api/v1/runs").json(), [])

    def test_portfolio_rejects_different_valid_horizons(self):
        sku_a = PORTFOLIO["skus"][0]
        sku_b = {**sku_a, "sku_id": "B", "config": {"horizon": 1, "lead_time": 1}}
        with TestClient(create_app(self.path)) as client:
            for sku in (sku_a, sku_b):
                response = client.post("/api/v1/portfolio-optimize", json={**PORTFOLIO, "skus": [sku]})
                self.assertEqual(response.status_code, 200, response.text)
            response = client.post("/api/v1/portfolio-optimize", json={**PORTFOLIO, "skus": [sku_a, sku_b]})
            self.assertEqual(response.status_code, 422, response.text)

    def test_portfolio_validation_and_error_redaction(self):
        sku = PORTFOLIO["skus"][0]
        invalid = [
            {"skus": []}, {"skus": [sku, sku]}, {"capacity": -1},
            {"capacity": True}, {"episodes": 501}, {"episodes": "3"},
            {"skus": [{**sku, "sku_id": "../private"}]},
            {"skus": [{**sku, "targets": [True]}]},
            {"skus": [{**sku, "targets": [1, 1]}]},
            {"skus": [{**sku, "space_per_unit": 0}]},
            {"skus": [{**sku, "config": {"path": "private"}}]},
            {"skus": [{**sku, "targets": list(range(500))}, PORTFOLIO["skus"][1]]},
            {"skus": [{**sku, "config": {"horizon": 1000, "lead_time": 1000}}]},
            {"tuning_seed": 100, "test_seed": 105}, {"kernel": "/tmp/private"},
        ]
        with TestClient(create_app(self.path), raise_server_exceptions=False) as client:
            for update in invalid:
                with self.subTest(update=update):
                    response = client.post("/api/v1/portfolio-optimize", json={**PORTFOLIO, **update})
                    self.assertEqual(response.status_code, 422, response.text)
                    self.assertNotIn("private", response.text)
            response = client.post("/api/v1/portfolio-optimize",
                                   content='{"capacity":1,"skus":[{"sku_id":"A","targets":[1],"service_target":NaN}]}',
                                   headers={"Content-Type": "application/json"})
            self.assertEqual(response.status_code, 422, response.text)
            with patch("src.api.from_json", side_effect=OSError("private path")):
                response = client.post("/api/v1/portfolio-optimize", json=PORTFOLIO)
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("private path", response.text)
            self.assertEqual(client.post("/api/v1/portfolio-optimize", json=PORTFOLIO).status_code, 200)

    def test_portfolio_shares_simulation_lock(self):
        entered, release = Event(), Event()
        responses = []

        def delayed(data):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization failed")
            return from_json(data)

        with TestClient(create_app(self.path)) as client, patch("src.api.from_json", delayed):
            thread = Thread(target=lambda: responses.append(
                client.post("/api/v1/portfolio-optimize", json=PORTFOLIO)))
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(client.post("/api/v1/risk-runs", json=SETTINGS).status_code, 429)
                self.assertEqual(client.post("/api/v1/optimize",
                                             json={"targets": [10], "episodes": 2}).status_code, 429)
                self.assertEqual(client.post("/api/v1/portfolio-optimize",
                                             json=PORTFOLIO).status_code, 429)
            finally:
                release.set()
                thread.join(6)
            self.assertFalse(thread.is_alive())
            self.assertEqual(responses[0].status_code, 200)

    def test_network_matches_core_and_does_not_persist(self):
        with TestClient(create_app(self.path)) as client:
            response = client.post("/api/v1/network-optimize", json=NETWORK)
            self.assertEqual(response.status_code, 200, response.text)
            expected = network_from_json(NETWORK)
            self.assertEqual(expected["status"], "feasible")
            self.assertEqual(response.json(), {"report": expected})
            infeasible = client.post("/api/v1/network-optimize", json={**NETWORK, "capacity": 0})
            self.assertEqual(infeasible.status_code, 200)
            self.assertIsNone(infeasible.json()["report"]["allocation"])
            self.assertEqual(client.get("/api/v1/runs").json(), [])

    def test_network_validation_and_safe_errors(self):
        warehouse = NETWORK["warehouses"][0]
        sku = warehouse["skus"][0]
        invalid = [
            {"warehouses": [warehouse]}, {"warehouses": [warehouse, warehouse]},
            {"capacity": True}, {"episodes": 501}, {"tuning_seed": 100, "test_seed": 105},
            {"warehouses": [{**warehouse, "skus": [sku, sku]}, NETWORK["warehouses"][1]]},
            {"warehouses": [{**warehouse, "warehouse_id": "../private"}, NETWORK["warehouses"][1]]},
            {"warehouses": [{**warehouse, "skus": [{**sku, "targets": [True]}]}, NETWORK["warehouses"][1]]},
            {"capacity": 10000, "warehouses": [{**w, "capacity": 10000} for w in NETWORK["warehouses"]]},
            {"kernel": "/tmp/private"},
        ]
        with TestClient(create_app(self.path), raise_server_exceptions=False) as client:
            for update in invalid:
                with self.subTest(update=update):
                    result = client.post("/api/v1/network-optimize", json={**NETWORK, **update})
                    self.assertEqual(result.status_code, 422, result.text)
                    self.assertNotIn("private", result.text)
            with patch("src.api.network_from_json", side_effect=OSError("private path")):
                result = client.post("/api/v1/network-optimize", json=NETWORK)
                self.assertEqual(result.status_code, 503)
                self.assertNotIn("private path", result.text)
            self.assertEqual(client.post("/api/v1/network-optimize", json=NETWORK).status_code, 200)

    def test_network_rejects_simulation_work_before_assessing_targets(self):
        # Keep the horizons equal and budgets small so neither the shared-horizon
        # guard nor the dynamic-programming guard masks the simulation-work bound.
        request = {**NETWORK, "warehouses": [
            {**w, "skus": [{**s, "config": {"horizon": 1000, "lead_time": 1000}}
                           for s in w["skus"]]} for w in NETWORK["warehouses"]]}
        with patch("src.network_optimization._assess_target") as assess:
            with self.assertRaisesRegex(ValueError, "simulation-work budget"):
                network_from_json(request)
            with TestClient(create_app(self.path)) as client:
                response = client.post("/api/v1/network-optimize", json=request)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(response.json()["detail"],
                                 "Invalid network configuration or search limits.")
            assess.assert_not_called()

    def test_network_shares_simulation_lock(self):
        entered, release = Event(), Event()
        responses = []

        def delayed(data):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization failed")
            return network_from_json(data)

        with TestClient(create_app(self.path)) as client, patch("src.api.network_from_json", delayed):
            thread = Thread(target=lambda: responses.append(
                client.post("/api/v1/network-optimize", json=NETWORK)))
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(client.post("/api/v1/risk-runs", json=SETTINGS).status_code, 429)
                self.assertEqual(client.post("/api/v1/portfolio-optimize", json=PORTFOLIO).status_code, 429)
                self.assertEqual(client.post("/api/v1/network-optimize", json=NETWORK).status_code, 429)
                self.assertEqual(client.post("/api/v1/echelon-optimize", json=ECHELON).status_code, 429)
            finally:
                release.set()
                thread.join(6)
            self.assertFalse(thread.is_alive())
            self.assertEqual(responses[0].status_code, 200)

    def test_transfer_matches_core_and_does_not_persist(self):
        with TestClient(create_app(self.path)) as client:
            response = client.post("/api/v1/stock-transfers", json=TRANSFERS)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {"report": transfers_from_json(TRANSFERS)})
            self.assertEqual(response.json()["report"]["total_units_transferred"], 5)
            empty = client.post("/api/v1/stock-transfers", json={**TRANSFERS, "lanes": []})
            self.assertEqual(empty.status_code, 200)
            self.assertEqual(empty.json()["report"]["transfers"], [])
            self.assertEqual(client.get("/api/v1/runs").json(), [])

    def test_transfer_validation_and_safe_errors(self):
        site = TRANSFERS["sites"][0]
        lane = TRANSFERS["lanes"][0]
        invalid = [
            {"sites": [site]}, {"sites": [site, site]},
            {"sites": [{**site, "stock": True}, TRANSFERS["sites"][1]]},
            {"sites": [{**site, "warehouse_id": "../private"}, TRANSFERS["sites"][1]]},
            {"lanes": [{**lane, "destination": "X"}]},
            {"lanes": [{**lane, "destination": "A"}]},
            {"lanes": [lane, lane]}, {"lanes": [{**lane, "capacity": 10001}]},
            {"lanes": [{**lane, "unit_cost_cents": -1}]}, {"path": "/tmp/private"},
        ]
        with TestClient(create_app(self.path), raise_server_exceptions=False) as client:
            for update in invalid:
                with self.subTest(update=update):
                    result = client.post("/api/v1/stock-transfers", json={**TRANSFERS, **update})
                    self.assertEqual(result.status_code, 422, result.text)
                    self.assertNotIn("private", result.text)
            with patch("src.api.transfers_from_json", side_effect=OSError("private path")):
                result = client.post("/api/v1/stock-transfers", json=TRANSFERS)
                self.assertEqual(result.status_code, 503)
                self.assertNotIn("private path", result.text)
            self.assertEqual(client.post("/api/v1/stock-transfers", json=TRANSFERS).status_code, 200)

    def test_transfer_shares_simulation_lock(self):
        entered, release = Event(), Event()
        responses = []

        def delayed(data):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization failed")
            return transfers_from_json(data)

        with TestClient(create_app(self.path)) as client, patch("src.api.transfers_from_json", delayed):
            thread = Thread(target=lambda: responses.append(client.post("/api/v1/stock-transfers", json=TRANSFERS)))
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(client.post("/api/v1/risk-runs", json=SETTINGS).status_code, 429)
                self.assertEqual(client.post("/api/v1/stock-transfers", json=TRANSFERS).status_code, 429)
                self.assertEqual(client.post("/api/v1/network-optimize", json=NETWORK).status_code, 429)
                self.assertEqual(client.post("/api/v1/echelon-optimize", json=ECHELON).status_code, 429)
            finally:
                release.set()
                thread.join(6)
            self.assertFalse(thread.is_alive())
            self.assertEqual(responses[0].status_code, 200)

    def test_echelon_matches_core_and_does_not_persist(self):
        with TestClient(create_app(self.path)) as client:
            response = client.post("/api/v1/echelon-optimize", json=ECHELON)
            self.assertEqual(response.status_code, 200, response.text)
            expected = echelon_from_json(ECHELON)
            self.assertEqual(expected["status"], "feasible")
            self.assertEqual(response.json(), {"report": expected})
            retailers = [{**r, "max_demand": 0, "service_target": 0}
                         for r in ECHELON["retailers"]]
            response = client.post("/api/v1/echelon-optimize",
                                   json={**ECHELON, "retailers": retailers})
            self.assertEqual(response.status_code, 200, response.text)
            report = response.json()["report"]
            self.assertEqual(report["status"], "infeasible")
            self.assertIsNone(report["selected_tuning"])
            self.assertIsNone(report["held_out"])
            self.assertEqual(client.get("/api/v1/runs").json(), [])

    def test_echelon_validation_and_error_redaction(self):
        retailer = ECHELON["retailers"][0]
        invalid = [
            {"retailers": []}, {"retailers": [retailer, retailer]},
            {"retailers": [{**retailer, "retailer_id": "../private"}]},
            {"retailers": [{**retailer, "service_target": True}]},
            {"depot": {**ECHELON["depot"], "lead_time": 0}},
            {"depot": {**ECHELON["depot"], "path": "private"}},
            {"targets": [True]}, {"targets": [1, 1]}, {"targets": []},
            {"horizon": 366}, {"episodes": 501}, {"episodes": True},
            {"tuning_seed": 1, "test_seed": 2}, {"test_seed": -1},
            {"targets": list(range(100)), "episodes": 500, "horizon": 365},
            {"kernel": "/tmp/private"},
        ]
        with TestClient(create_app(self.path), raise_server_exceptions=False) as client:
            for update in invalid:
                with self.subTest(update=update):
                    response = client.post("/api/v1/echelon-optimize", json={**ECHELON, **update})
                    self.assertEqual(response.status_code, 422, response.text)
                    self.assertNotIn("private", response.text)
            with patch("src.api.echelon_from_json", side_effect=OSError("private path")):
                response = client.post("/api/v1/echelon-optimize", json=ECHELON)
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("private path", response.text)
            self.assertEqual(client.post("/api/v1/echelon-optimize", json=ECHELON).status_code, 200)

    def test_echelon_shares_simulation_lock(self):
        entered, release = Event(), Event()
        responses = []

        def delayed(data):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization failed")
            return echelon_from_json(data)

        with TestClient(create_app(self.path)) as client, patch("src.api.echelon_from_json", delayed):
            thread = Thread(target=lambda: responses.append(
                client.post("/api/v1/echelon-optimize", json=ECHELON)))
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(client.post("/api/v1/risk-runs", json=SETTINGS).status_code, 429)
                self.assertEqual(client.post("/api/v1/echelon-optimize", json=ECHELON).status_code, 429)
            finally:
                release.set()
                thread.join(6)
            self.assertFalse(thread.is_alive())
            self.assertEqual(responses[0].status_code, 200)

    def test_disruption_matches_core_and_does_not_persist(self):
        with TestClient(create_app(self.path)) as client:
            response = client.post("/api/v1/echelon-disruption", json=DISRUPTION)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {"report": disruption_from_json(DISRUPTION)})
            noop = client.post("/api/v1/echelon-disruption",
                               json={**DISRUPTION, "outage_cap": 30}).json()["report"]
            self.assertEqual(noop["normal"], noop["disrupted"])
            self.assertEqual(client.get("/api/v1/runs").json(), [])

    def test_disruption_validation_and_error_redaction(self):
        invalid = [
            {"outage_start": 0}, {"outage_start": 29}, {"outage_duration": True},
            {"outage_cap": 31}, {"outage_cap": -1}, {"episodes": 501},
            {"seed": True}, {"target": "15"}, {"horizon": 366},
            {"retailers": [ECHELON["retailers"][0]] * 2},
            {"depot": {**ECHELON["depot"], "path": "private"}},
            {"retailers": [{**ECHELON["retailers"][0], "lead_time": 30,
                            "retailer_id": str(i)} for i in range(10)],
             "horizon": 365, "episodes": 500},
            {"kernel": "/private"},
        ]
        with TestClient(create_app(self.path), raise_server_exceptions=False) as client:
            for update in invalid:
                with self.subTest(update=update):
                    res = client.post("/api/v1/echelon-disruption", json={**DISRUPTION, **update})
                    self.assertEqual(res.status_code, 422, res.text)
                    self.assertNotIn("private", res.text)
            with patch("src.api.disruption_from_json", side_effect=OSError("private path")):
                res = client.post("/api/v1/echelon-disruption", json=DISRUPTION)
                self.assertEqual(res.status_code, 503)
                self.assertNotIn("private path", res.text)
            self.assertEqual(client.post("/api/v1/echelon-disruption", json=DISRUPTION).status_code, 200)

    def test_disruption_shares_simulation_lock(self):
        entered, release = Event(), Event()
        responses = []

        def delayed(data):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization failed")
            return disruption_from_json(data)

        with TestClient(create_app(self.path)) as client, patch("src.api.disruption_from_json", delayed):
            thread = Thread(target=lambda: responses.append(
                client.post("/api/v1/echelon-disruption", json=DISRUPTION)))
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(client.post("/api/v1/risk-runs", json=SETTINGS).status_code, 429)
                self.assertEqual(client.post("/api/v1/echelon-optimize", json=ECHELON).status_code, 429)
            finally:
                release.set()
                thread.join(6)
            self.assertFalse(thread.is_alive())
            self.assertEqual(responses[0].status_code, 200)

    def test_recovery_matches_core_and_does_not_persist(self):
        with TestClient(create_app(self.path)) as client:
            response = client.post("/api/v1/recovery-optimize", json=RECOVERY)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {"report": recovery_from_json(RECOVERY)})
            self.assertEqual(response.json()["report"]["status"], "feasible")
            self.assertIsNotNone(response.json()["report"]["held_out"])
            sites = [{**r, "max_demand": 0} for r in RECOVERY["retailers"]]
            response = client.post("/api/v1/recovery-optimize", json={**RECOVERY, "retailers": sites})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["report"]["status"], "infeasible")
            self.assertIsNone(response.json()["report"]["held_out"])
            self.assertEqual(client.get("/api/v1/runs").json(), [])

    def test_recovery_validation_and_error_redaction(self):
        invalid = [
            {"boosts": []}, {"boosts": [True]}, {"boosts": [1, 1]},
            {"boosts": [10000]}, {"recovery_periods": [18]}, {"recovery_periods": [0]},
            {"boosts": list(range(1, 11)), "recovery_periods": list(range(1, 11))},
            {"outage_cap": 30}, {"outage_start": 29}, {"episodes": 501},
            {"tuning_seed": 20, "test_seed": 21}, {"test_seed": True},
            {"horizon": 365, "episodes": 500, "boosts": list(range(1, 10)),
             "recovery_periods": list(range(1, 10))},
            {"kernel": "/private"},
        ]
        with TestClient(create_app(self.path), raise_server_exceptions=False) as client:
            for update in invalid:
                with self.subTest(update=update):
                    res = client.post("/api/v1/recovery-optimize", json={**RECOVERY, **update})
                    self.assertEqual(res.status_code, 422, res.text)
                    self.assertNotIn("private", res.text)
            with patch("src.api.recovery_from_json", side_effect=OSError("private path")):
                res = client.post("/api/v1/recovery-optimize", json=RECOVERY)
                self.assertEqual(res.status_code, 503)
                self.assertNotIn("private path", res.text)
            self.assertEqual(client.post("/api/v1/recovery-optimize", json=RECOVERY).status_code, 200)

    def test_recovery_combined_grid_limit_before_simulation(self):
        with TestClient(create_app(self.path)) as client:
            oversized = {**RECOVERY, "boosts": list(range(1, 11)),
                         "recovery_periods": list(range(1, 11))}
            with patch("src.api.recovery_from_json", wraps=recovery_from_json) as core:
                response = client.post("/api/v1/recovery-optimize", json=oversized)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(response.json()["detail"], [{
                    "loc": ["body"],
                    "msg": "At most 99 uplift-duration combinations (100 policies including the baseline).",
                    "type": "recovery_policy_grid_limit",
                }])
                core.assert_not_called()
            boundary = {**RECOVERY, "boosts": list(range(1, 10)),
                        "recovery_periods": list(range(1, 12))}
            response = client.post("/api/v1/recovery-optimize", json=boundary)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(len(response.json()["report"]["candidates"]), 100)

    def test_recovery_shares_simulation_lock(self):
        entered, release = Event(), Event()
        responses = []

        def delayed(data):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization failed")
            return recovery_from_json(data)

        with TestClient(create_app(self.path)) as client, patch("src.api.recovery_from_json", delayed):
            thread = Thread(target=lambda: responses.append(
                client.post("/api/v1/recovery-optimize", json=RECOVERY)))
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(client.post("/api/v1/risk-runs", json=SETTINGS).status_code, 429)
                self.assertEqual(client.post("/api/v1/echelon-disruption", json=DISRUPTION).status_code, 429)
            finally:
                release.set()
                thread.join(6)
            self.assertFalse(thread.is_alive())
            self.assertEqual(responses[0].status_code, 200)

    def test_budget_policy_api_parity_and_validation(self):
        payload = json.loads((Path(__file__).resolve().parents[1] /
                              "examples/budget-policy-comparison.json").read_text())
        with TestClient(create_app(self.path)) as client:
            endpoint = "/api/v1/budget-policy-comparison"
            response = client.post(endpoint, json=payload)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {"report": budget_policy_from_json(payload)})
            schema = client.get("/openapi.json").json()["paths"][endpoint]["post"]["requestBody"]["content"]["application/json"]["schema"]
            self.assertEqual(set(schema["properties"]), set(payload))
            sku_schema = schema["properties"]["skus"]["items"]
            self.assertEqual(set(sku_schema["properties"]), set(payload["skus"][0]))
            self.assertEqual(set(sku_schema["properties"]["config"]["properties"]),
                             set(payload["skus"][0]["config"]))
            duplicate = json.dumps(payload)[:-1] + ', "daily_budget_cents": 0}'
            # Without the strict duplicate check this otherwise-valid document would succeed.
            self.assertEqual(client.post(endpoint, json=json.loads(duplicate)).status_code, 200)
            response = client.post(endpoint, content=duplicate, headers={"Content-Type": "application/json"})
            self.assertEqual(response.status_code, 422)
            self.assertIn("Invalid or ambiguous budget policy JSON", response.text)
            invalid = [
                json.dumps({**payload, "seeds": [True]}),
                json.dumps({**payload, "targets": {"A": 5}}),
                json.dumps({**payload, "seeds": [1, 1]}),
                json.dumps({**payload, "unknown": "/private"}),
            ]
            for raw in invalid:
                response = client.post(endpoint, content=raw, headers={"Content-Type": "application/json"})
                self.assertEqual(response.status_code, 422, response.text)
                self.assertNotIn("/private", response.text)
            with patch("src.api.budget_policy_from_json", wraps=budget_policy_from_json) as core:
                for headers in ({}, {"Content-Type": "text/plain", "Origin": "https://example.invalid"},
                                {"Content-Type": "application/x-www-form-urlencoded"}):
                    self.assertEqual(client.post(endpoint, content=json.dumps(payload),
                                                 headers=headers).status_code, 415)
                core.assert_not_called()
            self.assertEqual(client.post(endpoint, content=json.dumps(payload),
                                         headers={"Content-Type": "Application/JSON; charset=utf-8"}).status_code, 200)
            self.assertEqual(client.post(endpoint, content=b" " * 16385,
                                         headers={"Content-Type": "application/json"}).status_code, 413)
            with patch("src.api.budget_policy_from_json", side_effect=OSError("private path")):
                response = client.post(endpoint, json=payload)
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("private path", response.text)
            self.assertEqual(client.post(endpoint, json=payload).status_code, 200)
            self.assertEqual(client.get("/api/v1/runs").json(), [])

    def test_budget_policy_shares_simulation_lock(self):
        payload = json.loads((Path(__file__).resolve().parents[1] /
                              "examples/budget-policy-comparison.json").read_text())
        entered, release = Event(), Event()
        responses = []

        def delayed(data):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization failed")
            return budget_policy_from_json(data)

        with TestClient(create_app(self.path)) as client, patch("src.api.budget_policy_from_json", delayed):
            thread = Thread(target=lambda: responses.append(
                client.post("/api/v1/budget-policy-comparison", json=payload)))
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(client.post("/api/v1/risk-runs", json=SETTINGS).status_code, 429)
                self.assertEqual(client.post("/api/v1/budget-policy-comparison", json=payload).status_code, 429)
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
