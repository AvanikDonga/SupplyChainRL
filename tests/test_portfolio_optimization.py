import itertools
import json
import random
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from src.inventory import Config
from src.portfolio_optimization import SKU, _choose, demo, from_json, optimize_portfolio


def candidate(target, cost, space=1, feasible=True):
    return {"target_units": target, "total_cost_cents": cost,
            "planning_capacity": target * space, "meets_service_target": feasible}


class PortfolioTests(unittest.TestCase):
    def test_exact_allocator_matches_exhaustive_search(self):
        rng = random.Random(913)
        for _ in range(120):
            groups = [[candidate(t, rng.randrange(20), rng.randrange(1, 4), rng.random() > .2)
                       for t in range(4)] for _ in range(3)]
            cap = rng.randrange(13)
            options = []
            for rows in itertools.product(*groups):
                size = sum(r["planning_capacity"] for r in rows)
                if size <= cap and all(r["meets_service_target"] for r in rows):
                    options.append((sum(r["total_cost_cents"] for r in rows), size,
                                    tuple(r["target_units"] for r in rows)))
            expected = min(options)[2] if options else None
            self.assertEqual(_choose(groups, cap), expected)

    def test_capacity_changes_cost_optimum_and_ties(self):
        groups = [[candidate(1, 10), candidate(2, 1)],
                  [candidate(1, 9), candidate(2, 0)]]
        self.assertEqual(_choose(groups, 4), (2, 2))
        self.assertEqual(_choose(groups, 3), (1, 2))  # equal cost, lexicographic
        self.assertIsNone(_choose(groups, 1))
        self.assertEqual(_choose([[candidate(0, 5), candidate(1, 5)]], 1), (0,))
        # Integer costs above float precision cannot collapse into artificial ties.
        self.assertEqual(_choose([[candidate(0, 2**60 + 1), candidate(1, 2**60)]], 1), (1,))

    def test_held_out_only_after_joint_selection_and_no_reselection(self):
        skus = [SKU("B", Config(), (1, 2), 0.9), SKU("A", Config(), (1, 2), 0.9)]
        calls = []

        def evaluated(config, policy, seeds):
            seeds = list(seeds)
            target = policy((0, 0, 0, 0, 0))
            calls.append((target, seeds))
            # All tuning choices feasible; larger targets cheaper. Held-out
            # demand is never served, but selected targets must remain fixed.
            return {"episodes": [{"cost_cents": 10 - target, "demand": 10,
                                  "served": 10 if seed < 200 else 0,
                                  "lost": 0 if seed < 200 else 10} for seed in seeds]}

        with patch("src.portfolio_optimization.evaluate_policy", side_effect=evaluated):
            r = optimize_portfolio(skus, capacity=3, episodes=2, tuning_seed=100, test_seed=200)
        self.assertEqual(calls, [(1, [100, 101]), (2, [100, 101]),
                                 (1, [102, 103]), (2, [102, 103]),
                                 (1, [200, 201]), (2, [202, 203])])
        self.assertEqual([x["sku_id"] for x in r["allocation"]["items"]], ["A", "B"])
        self.assertFalse(r["allocation"]["all_held_out_service_targets_met"])
        self.assertEqual(r["allocation"]["planning_capacity_used"], 3)

    @patch("src.portfolio_optimization.evaluate_policy")
    def test_infeasible_never_runs_held_out(self, evaluate):
        evaluate.return_value = {"episodes": [{"cost_cents": 1, "demand": 0, "served": 0,
                                                "lost": 0}] * 2}
        r = optimize_portfolio([SKU("A", Config(max_demand=0), (0, 1), 0)], capacity=10, episodes=2)
        self.assertEqual(r["status"], "infeasible")
        self.assertIsNone(r["allocation"])
        self.assertEqual(evaluate.call_count, 2)

    def test_real_demo_is_reproducible_and_capacity_bound(self):
        report = demo()
        self.assertEqual(report, demo())
        self.assertEqual(report["status"], "feasible")
        allocation = report["allocation"]
        self.assertEqual(allocation["planning_capacity_used"], 75)
        self.assertEqual(allocation["planning_capacity_remaining"], 0)
        self.assertEqual([i["selected_tuning"]["target_units"] for i in allocation["items"]], [15, 25, 10])
        self.assertTrue(allocation["all_held_out_service_targets_met"])
        self.assertEqual(allocation["tuning_mean_total_cost_cents"], 10891.15)
        self.assertEqual(json.loads(json.dumps(report, allow_nan=False)), report)

    def test_validation_and_order_invariance(self):
        a, b = SKU("A", Config(), (4, 0), .1), SKU("B", Config(), (0, 5), .1)
        self.assertEqual(optimize_portfolio([a, b], capacity=9, episodes=2),
                         optimize_portfolio([b, a], capacity=9, episodes=2))
        for args in ({"capacity": True}, {"capacity": -1}, {"capacity": 10001},
                     {"capacity": 1, "episodes": 1},
                     {"capacity": 1, "episodes": 2, "tuning_seed": 100, "test_seed": 103}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                optimize_portfolio([a, b], **args)
        for rows in ([], [a, a], [a, SKU("B", Config(horizon=31), (1,))],
                     [SKU("large", Config(horizon=1000, lead_time=100), (1, 2))]):
            with self.assertRaises(ValueError):
                optimize_portfolio(rows, capacity=1, episodes=100)
        for kwargs in ({"targets": (1, 1)}, {"targets": (True,)}, {"service_target": float("nan")},
                       {"service_target": True}, {"space_per_unit": 0}, {"sku_id": "bad id"}):
            with self.assertRaises(ValueError):
                SKU(**(dict(sku_id="A", config=Config(), targets=(1,)) | kwargs))

    def test_json_input(self):
        report = from_json({"skus": [{"sku_id": "A", "targets": [0, 20], "service_target": 0.1}],
                            "capacity": 20, "episodes": 2})
        self.assertEqual(report["status"], "feasible")
        with self.assertRaises(ValueError):
            from_json({"skus": [], "capacity": 1, "ignored": True})
        with self.assertRaises(ValueError):
            from_json({"skus": [{"sku_id": "A", "targets": [0], "config": []}], "capacity": 1})

    def test_cli_rejects_deeply_nested_json_without_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "portfolio.json"
            path.write_text("[" * 10000 + "0" + "]" * 10000, encoding="utf-8")
            result = subprocess.run([sys.executable, "-m", "src.portfolio_optimization",
                                     "--input", str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("JSON nesting exceeds supported depth", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
