import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.echelon_planning import Depot, Retailer, _allocate, _episode, demo, from_json, optimize_echelon


class EchelonTests(unittest.TestCase):
    def test_rationing(self):
        self.assertEqual(_allocate([3, 3, 3], 5), [2, 2, 1])
        self.assertEqual(_allocate([0, 0], 2), [0, 0])
        rng = random.Random(74)
        for _ in range(300):
            requests = [rng.randrange(20) for _ in range(5)]
            stock = rng.randrange(80)
            given = _allocate(requests, stock)
            self.assertEqual(sum(given), min(stock, sum(requests)))
            self.assertTrue(all(0 <= g <= r for g, r in zip(given, requests)))

    def test_conservation(self):
        depot = Depot(20, 3, 12, 2, 3, 4)
        retailers = [Retailer("A", 4, 10, 5, 2, 1, 20),
                     Retailer("B", 2, 12, 8, 1, 3, 30)]
        for seed in range(50):
            row = _episode(depot, retailers, 18, 30, seed)
            self.assertEqual(depot.initial_stock + row["purchased_units"],
                             row["depot_stock"] + row["upstream_in_transit"] + row["dispatched_units"])
            self.assertEqual(sum(r.initial_stock for r in retailers) + row["dispatched_units"],
                             sum(row["retailer_stock"]) + sum(row["retailer_in_transit"]) + sum(row["served"]))
            self.assertTrue(all(0 <= s <= d for s, d in zip(row["served"], row["demand"])))
            self.assertEqual(row["cost_cents"], row["holding_cost_cents"] + row["shortage_cost_cents"]
                             + 3 * row["purchased_units"] + 4 * row["dispatched_units"])

    def test_lead_times_and_no_early_receipts(self):
        depot = Depot(0, 1, 10, 0, 1, 1)
        sites = [Retailer("A", 0, 5, 0, 1, 0, 0)]
        one = _episode(depot, sites, 5, 1, 1)
        self.assertEqual((one["purchased_units"], one["dispatched_units"], one["retailer_stock"]), (5, 0, [0]))
        two = _episode(depot, sites, 5, 2, 1)
        self.assertEqual((two["dispatched_units"], two["retailer_stock"], two["retailer_in_transit"]), (5, [0], [5]))
        three = _episode(depot, sites, 5, 3, 1)
        self.assertEqual(three["retailer_stock"], [5])

    def test_distinct_longer_lead_times_arrive_in_exact_periods(self):
        depot = Depot(0, 2, 10, 0, 1, 1)
        sites = [Retailer("A", 0, 5, 0, 3, 0, 0),
                 Retailer("B", 0, 5, 0, 4, 0, 0)]
        # First order at period 1; depot receives at 3, dispatches immediately.
        # A receives at 6, B at 7. No demand means no ambiguity about stock.
        for horizon in range(1, 8):
            with self.subTest(horizon=horizon):
                row = _episode(depot, sites, 10, horizon, 1)
                self.assertEqual(row["dispatched_units"], 0 if horizon < 3 else 10)
                self.assertEqual(row["retailer_stock"],
                                 [5 if horizon >= 6 else 0, 5 if horizon >= 7 else 0])
                self.assertEqual(row["retailer_in_transit"],
                                 [5 if 3 <= horizon < 6 else 0,
                                  5 if 3 <= horizon < 7 else 0])

    def test_selection_and_held_out_failure_no_reselection(self):
        depot = Depot(0, 1, 10, 0, 1, 1)
        sites = [Retailer("A", 0, 5, 4, 1, 0, 5)]
        calls = []

        def evaluate(depot, retailers, target, horizon, seed, episodes):
            calls.append((target, seed))
            return {"depot_target": target, "total_cost_cents": 1,
                    "all_service_targets_met": seed == 100 and target > 0}

        with patch("src.echelon_planning._evaluate", side_effect=evaluate):
            r = optimize_echelon(depot, sites, [2, 0, 1], horizon=3, episodes=2,
                                 tuning_seed=100, test_seed=200)
        self.assertEqual(calls, [(0, 100), (1, 100), (2, 100), (1, 200)])
        self.assertEqual(r["selected_tuning"]["depot_target"], 1)
        self.assertFalse(r["held_out"]["all_service_targets_met"])
        calls.clear()
        with patch("src.echelon_planning._evaluate", side_effect=evaluate):
            r = optimize_echelon(depot, sites, [0], horizon=3, episodes=2,
                                 tuning_seed=100, test_seed=200)
        self.assertEqual(calls, [(0, 100)])
        self.assertIsNone(r["held_out"])

    def test_demo_deterministic(self):
        a = demo()
        self.assertEqual(a, demo())
        self.assertEqual(a["selected_tuning"]["depot_target"], 15)
        self.assertEqual(a["held_out"]["mean_cost_cents"], 4145.775)
        self.assertTrue(a["held_out"]["all_service_targets_met"])
        data = {k: a[k] for k in ("depot", "retailers", "horizon", "tuning_seed", "test_seed")}
        data["targets"] = [c["depot_target"] for c in a["candidates"]]
        data["episodes"] = a["episodes_per_evaluation"]
        data["retailers"] = data["retailers"][::-1]
        self.assertEqual(from_json(data), a)

    def test_validation_and_no_demand(self):
        depot = Depot(20, 2, 10, 1, 2, 3)
        r = Retailer("A", 1, 5, 0, 1, 1, 2, 0)
        self.assertEqual(optimize_echelon(depot, [r], [1], episodes=2)["status"], "infeasible")
        for args in ({"episodes": True}, {"tuning_seed": 1, "test_seed": 2},
                     {"test_seed": 2**63 - 1}, {"horizon": 366}):
            with self.assertRaises(ValueError):
                optimize_echelon(depot, [r], [1], **({"episodes": 2} | args))
        for targets in ([True], [], [1, 1]):
            with self.assertRaises(ValueError):
                optimize_echelon(depot, [r], targets)
        with self.assertRaises(ValueError):
            optimize_echelon(depot, [r, r], [1])
        with self.assertRaises(ValueError):
            optimize_echelon(depot, [r], list(range(100)), episodes=1000, horizon=365)
        with self.assertRaises(ValueError):
            Retailer("A", 1, 2, 3, 0, 1, 1)
        with self.assertRaises(ValueError):
            from_json({"depot": {}, "retailers": [], "targets": [1]})

    def test_cli(self):
        cmd = [sys.executable, "-m", "src.echelon_planning"]
        self.assertEqual(json.loads(subprocess.check_output(cmd + ["--demo"], text=True)), demo())
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.json"
            p.write_text("[" * 10000 + "0" + "]" * 10000, encoding="utf-8")
            bad = subprocess.run(cmd + ["--input", str(p)], capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2)
            self.assertNotIn("Traceback", bad.stderr)


if __name__ == "__main__":
    unittest.main()
