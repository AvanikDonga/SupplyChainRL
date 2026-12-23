import itertools
import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.inventory import Config
from src.network_optimization import Warehouse, _choose_network, demo, from_json, optimize_network
from src.portfolio_optimization import SKU


def candidate(target, cost, weight=1, feasible=True):
    return {"target_units": target, "total_cost_cents": cost,
            "planning_capacity": target * weight, "meets_service_target": feasible}


class NetworkTests(unittest.TestCase):
    def test_exact_against_exhaustive_search(self):
        rng = random.Random(421)
        for _ in range(120):
            groups = [[candidate(t, rng.randrange(10), rng.randrange(1, 4), rng.random() > .2)
                       for t in range(4)] for _ in range(4)]
            a, b, total = (rng.randrange(13) for _ in range(3))
            options = []
            for rows in itertools.product(*groups):
                left = sum(r["planning_capacity"] for r in rows[:2])
                right = sum(r["planning_capacity"] for r in rows[2:])
                if left <= a and right <= b and left + right <= total and all(
                        r["meets_service_target"] for r in rows):
                    options.append((sum(r["total_cost_cents"] for r in rows), left + right,
                                    tuple(r["target_units"] for r in rows)))
            self.assertEqual(_choose_network([(a, groups[:2]), (b, groups[2:])], total),
                             min(options)[2] if options else None)

    def test_local_and_global_constraints_and_integer_ties(self):
        a = [[candidate(1, 10), candidate(2, 0)]]
        b = [[candidate(1, 9), candidate(2, 1)]]
        self.assertEqual(_choose_network([(2, a), (2, b)], 3), (2, 1))
        self.assertEqual(_choose_network([(1, a), (2, b)], 3), (1, 2))
        self.assertIsNone(_choose_network([(1, a), (0, b)], 4))
        self.assertEqual(_choose_network([(2, a), (2, a)], 3), (1, 2))
        self.assertEqual(_choose_network([(1, [[candidate(0, 2**60 + 1),
                                                candidate(1, 2**60)]]), (1, b)], 2), (1, 1))

    def test_selection_excludes_held_out_and_infeasible_skips_test(self):
        sku = SKU("A", Config(), (1, 2), .8)
        sites = [Warehouse("South", 2, (sku,)), Warehouse("North", 2, (sku,))]
        calls = []

        def assess(sku, target, start, episodes):
            calls.append((target, start, episodes))
            return candidate(target, 10 - target, feasible=start < 200)

        with patch("src.network_optimization._assess_target", side_effect=assess):
            r = optimize_network(sites, capacity=3, episodes=2, tuning_seed=100, test_seed=200)
            self.assertEqual(calls, [(1, 100, 2), (2, 100, 2), (1, 102, 2), (2, 102, 2),
                                     (1, 200, 2), (2, 202, 2)])
            self.assertFalse(r["allocation"]["all_held_out_service_targets_met"])
            self.assertEqual(r["allocation"]["planning_capacity_used"], 3)
            calls.clear()
            r = optimize_network(sites, capacity=1, episodes=2, tuning_seed=100, test_seed=200)
            self.assertIsNone(r["allocation"])
            self.assertEqual(r["status"], "infeasible")
            self.assertEqual(len(calls), 4)

    def test_demo_matches_fixture_and_respects_budgets(self):
        r = demo()
        self.assertEqual(r, demo())
        self.assertEqual(r["status"], "feasible")
        a = r["allocation"]
        self.assertEqual(a["planning_capacity_used"], 70)
        self.assertEqual(a["tuning_mean_total_cost_cents"], 11440.85)
        self.assertEqual(a["held_out_mean_total_cost_cents"], 11481.25)
        self.assertTrue(a["all_held_out_service_targets_met"])
        self.assertEqual([w["planning_capacity_used"] for w in a["warehouses"]], [40, 30])
        self.assertEqual([[i["selected_tuning"]["target_units"] for i in w["items"]]
                          for w in a["warehouses"]], [[20, 10], [15, 15]])
        self.assertEqual(json.loads(json.dumps(r, allow_nan=False)), r)

    def test_validation_order_and_work_bounds(self):
        a = SKU("A", Config(), (0, 20), .1)
        b = SKU("B", Config(), (0, 20), .1)
        sites = [Warehouse("N", 40, (a, b)), Warehouse("S", 40, (a,))]
        self.assertEqual(optimize_network(sites, capacity=80, episodes=2),
                         optimize_network([sites[1], Warehouse("N", 40, (b, a))], capacity=80, episodes=2))
        for kwargs in ({"capacity": True}, {"capacity": -1}, {"capacity": 10001},
                       {"episodes": 1}, {"tuning_seed": 100, "test_seed": 105},
                       {"test_seed": 2**63 - 1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                optimize_network(sites, **({"capacity": 80, "episodes": 2} | kwargs))
        for invalid in ([sites[0]], [sites[0], sites[0]],
                        [sites[0], Warehouse("S", 40, (SKU("A", Config(horizon=31), (1,)),))],
                        [Warehouse(str(i), 40, tuple(SKU(str(j), Config(), (1,)) for j in range(11)))
                         for i in range(2)],
                        [Warehouse("N", 10000, (a,)), Warehouse("S", 10000, (a,))]):
            with self.assertRaises(ValueError):
                optimize_network(invalid, capacity=10000, episodes=2)
        for args in (("bad id", 40, (a,)), ("N", True, (a,)), ("N", 40, (a, a))):
            with self.assertRaises(ValueError):
                Warehouse(*args)
        with self.assertRaises(ValueError):
            optimize_network([Warehouse("N", 50, (SKU("A", Config(horizon=1000, lead_time=100), (1,)),)),
                              Warehouse("S", 50, (SKU("B", Config(horizon=1000, lead_time=100), (1,)),))],
                             capacity=50, episodes=100)

    def test_json_and_cli(self):
        data = {"warehouses": [{"warehouse_id": i, "capacity": 20,
                                "skus": [{"sku_id": "A", "targets": [0, 20],
                                          "service_target": .1}]} for i in ("N", "S")],
                "capacity": 40, "episodes": 2}
        self.assertEqual(from_json(data)["status"], "feasible")
        with self.assertRaises(ValueError):
            from_json(data | {"extra": True})
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "network.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            command = [sys.executable, "-m", "src.network_optimization", "--input", str(path)]
            self.assertEqual(json.loads(subprocess.check_output(command, text=True)), from_json(data))
            path.write_text("[" * 10000 + "0" + "]" * 10000, encoding="utf-8")
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
