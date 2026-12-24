import itertools
import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from src.stock_transfers import Lane, Site, demo, from_json, optimize_transfers


class TransferTests(unittest.TestCase):
    def test_randomized_exactness_against_enumeration(self):
        rng = random.Random(891)
        for _ in range(180):
            sites = [Site("A", rng.randrange(1, 5), 0, 0),
                     Site("B", rng.randrange(1, 5), 0, 0),
                     Site("C", 0, rng.randrange(1, 5), rng.randrange(9)),
                     Site("D", 0, rng.randrange(1, 5), rng.randrange(9))]
            lanes = [Lane(a, b, rng.randrange(4), rng.randrange(9))
                     for a in ("A", "B") for b in ("C", "D")]
            candidates = []
            for amounts in itertools.product(*(range(l.capacity + 1) for l in lanes)):
                if sum(amounts[:2]) > sites[0].stock or sum(amounts[2:]) > sites[1].stock:
                    continue
                c, d = amounts[0] + amounts[2], amounts[1] + amounts[3]
                if c > sites[2].target or d > sites[3].target:
                    continue
                cost = sum(a * l.unit_cost_cents for a, l in zip(amounts, lanes))
                cost += (sites[2].target - c) * sites[2].shortage_cost_cents
                cost += (sites[3].target - d) * sites[3].shortage_cost_cents
                candidates.append((cost, sum(amounts)))
            report = optimize_transfers(sites, lanes)
            self.assertEqual((report["optimized_cost_cents"], report["total_units_transferred"]),
                             min(candidates))
            self.assertEqual(report, optimize_transfers(sites[::-1], lanes[::-1]))
            self.assertEqual(sum(s["stock_before"] for s in report["sites"]),
                             sum(s["stock_after"] for s in report["sites"]))

    def test_residual_rerouting_beats_greedy(self):
        sites = [Site("A", 1, 0, 0), Site("B", 1, 0, 0),
                 Site("C", 0, 1, 100), Site("D", 0, 1, 100)]
        lanes = [Lane("A", "C", 1, 0), Lane("A", "D", 1, 1),
                 Lane("B", "C", 1, 1), Lane("B", "D", 1, 99)]
        r = optimize_transfers(sites, lanes)
        self.assertEqual(r["shipping_cost_cents"], 2)
        self.assertEqual(r["remaining_shortage_cost_cents"], 0)
        self.assertEqual([(t["origin"], t["destination"]) for t in r["transfers"]],
                         [("A", "D"), ("B", "C")])

    def test_no_unprofitable_or_indirect_shipments(self):
        sites = [Site("A", 4, 2, 10), Site("B", 2, 2, 10), Site("C", 0, 2, 10)]
        for lanes in ([Lane("A", "C", 2, 10)], [Lane("A", "C", 2, 11)],
                      [Lane("A", "B", 2, 1), Lane("B", "C", 2, 1)], []):
            r = optimize_transfers(sites, lanes)
            self.assertEqual(r["transfers"], [])
            self.assertEqual(r["optimized_cost_cents"], 20)

    def test_documented_warehouse_walkthrough(self):
        from src.network_optimization import demo as network_demo

        # Verify the manually carried targets in the public example remain
        # consistent with the deterministic network demo, not an implicit
        # connection between the two independent optimization models.
        allocation = network_demo()["allocation"]
        selected = {w["warehouse_id"]: item["selected_tuning"]["target_units"]
                    for w in allocation["warehouses"] for item in w["items"]
                    if item["sku_id"] == "A"}
        fixture = Path(__file__).resolve().parents[1] / "examples" / "warehouse-transfer.json"
        scenario = json.loads(fixture.read_text(encoding="utf-8"))
        self.assertEqual({s["warehouse_id"]: s["target"] for s in scenario["sites"]}, selected)
        report = from_json(scenario)
        self.assertEqual(report["transfers"], [{"origin": "North", "destination": "South",
                                                "units": 8, "cost_cents": 160}])
        self.assertEqual({s["warehouse_id"]: s["stock_after"] for s in report["sites"]},
                         {"North": 22, "South": 13})
        self.assertEqual(report["baseline_shortage_cost_cents"], 1500)
        self.assertEqual(report["remaining_shortage_cost_cents"], 300)
        self.assertEqual(report["optimized_cost_cents"], 460)
        self.assertEqual(report["modeled_savings_cents"], 1040)

    def test_capacity_and_stock_limits(self):
        r = optimize_transfers([Site("A", 4, 2, 0), Site("B", 0, 10, 100)],
                               [Lane("A", "B", 1, 1)])
        self.assertEqual(r["total_units_transferred"], 1)
        self.assertEqual([s["stock_after"] for s in r["sites"]], [3, 1])
        self.assertEqual(r["remaining_shortage_cost_cents"], 900)

    def test_validation(self):
        a, b = Site("A", 4, 2, 2), Site("B", 1, 3, 2)
        for bad in ([Lane("A", "X", 1, 1)], [Lane("A", "B", 1, 1)] * 2):
            with self.assertRaises(ValueError):
                optimize_transfers([a, b], bad)
        for bad in ([a], [a, a], [a, {}]):
            with self.assertRaises(ValueError):
                optimize_transfers(bad, [])
        for args in (("bad id", 1, 2, 3), ("A", True, 2, 3), ("A", 1, 2, -1)):
            with self.assertRaises(ValueError):
                Site(*args)
        with self.assertRaises(ValueError):
            Lane("A", "A", 1, 1)
        # Conservative work bound prevents oversized dense inputs.
        sites = [Site(str(i), 10000 if i < 6 else 0, 0 if i < 6 else 10000, 1)
                 for i in range(12)]
        lanes = [Lane(str(i), str(j), 10000, 0) for i in range(6) for j in range(6, 12)]
        with self.assertRaises(ValueError):
            optimize_transfers(sites, lanes)
        with self.assertRaises(ValueError):
            from_json({"sites": [], "lanes": [], "extra": True})

    def test_demo_and_cli(self):
        r = demo()
        self.assertEqual(r["total_units_transferred"], 50)
        self.assertEqual(r["optimized_cost_cents"], 1950)
        self.assertEqual(r["modeled_savings_cents"], 5700)
        self.assertEqual(json.loads(subprocess.check_output(
            [sys.executable, "-m", "src.stock_transfers", "--demo"], text=True)), r)
        payload = {"sites": [{"warehouse_id": "A", "stock": 2, "target": 0, "shortage_cost_cents": 0},
                             {"warehouse_id": "B", "stock": 0, "target": 2, "shortage_cost_cents": 2}],
                   "lanes": [{"origin": "A", "destination": "B", "capacity": 2, "unit_cost_cents": 1}]}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "input.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            cmd = [sys.executable, "-m", "src.stock_transfers", "--input", str(path)]
            self.assertEqual(json.loads(subprocess.check_output(cmd, text=True)), from_json(payload))
            path.write_text("[" * 10000 + "0" + "]" * 10000, encoding="utf-8")
            bad = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2)
            self.assertNotIn("Traceback", bad.stderr)


if __name__ == "__main__":
    unittest.main()
