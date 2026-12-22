from copy import deepcopy
import os
from pathlib import Path
import random
import subprocess
import sys
import unittest
from unittest.mock import patch

from src.inventory import Config
from src.policy_eval import evaluate_policy, order_up_to
from src.policy_optimization import optimize_targets, pareto_frontier


class PolicyOptimizationTests(unittest.TestCase):
    def test_reproducible_minimum_cost_feasible_selection(self):
        kwargs = dict(service_target=0.8, episodes=12)
        config = Config()
        report = optimize_targets(config, [30, 0, 15, 50], **kwargs)
        self.assertEqual(report, optimize_targets(config, [50, 15, 30, 0], **kwargs))
        feasible = [r for r in report["candidates"] if r["meets_aggregate_fill_target"]]
        self.assertTrue(feasible)
        expected = min(feasible, key=lambda r: (r["metrics"]["mean_cost_cents"], r["target_units"]))
        self.assertEqual(report["selected_tuning"], expected)
        self.assertEqual(report["held_out"]["target_units"], expected["target_units"])

    def test_no_feasible_and_no_demand(self):
        report = optimize_targets(Config(initial_stock=0), [0], episodes=5)
        self.assertIsNone(report["selected_tuning"])
        self.assertIsNone(report["held_out"])
        report = optimize_targets(Config(max_demand=0), [0, 5], service_target=0, episodes=5)
        self.assertIsNone(report["selected_tuning"])
        self.assertIsNone(report["candidates"][0]["metrics"]["aggregate_fill_rate"])
        self.assertEqual(report["pareto_frontier_tuning"], [])

    @patch("src.policy_optimization.evaluate_policy")
    def test_tie_break_and_held_out_not_used_for_selection(self, evaluate):
        def fake(config, policy, seeds):
            seeds = list(seeds)
            cost = 10
            served = 0 if seeds[0] == 20 else 1
            return {"episodes": [dict(seed=s, cost_cents=cost, demand=1,
                                       served=served, lost=1-served) for s in seeds]}
        evaluate.side_effect = fake
        report = optimize_targets(Config(), [10, 2, 5], episodes=2,
                                  tuning_seed=10, test_seed=20)
        self.assertEqual(report["selected_tuning"]["target_units"], 2)
        self.assertFalse(report["held_out"]["meets_aggregate_fill_target"])
        self.assertEqual([r["target_units"] for r in report["pareto_frontier_tuning"]],
                         [2, 5, 10])
        self.assertEqual([list(c.args[2]) for c in evaluate.call_args_list],
                         [[10, 11], [10, 11], [10, 11], [20, 21]])

    @staticmethod
    def candidate(target, cost, fill):
        return {"target_units": target, "metrics": {
            "mean_cost_cents": cost, "aggregate_fill_rate": fill}}

    def test_frontier_discards_dominated_rows_and_retains_exact_ties(self):
        rows = [self.candidate(8, 30, 0.9), self.candidate(3, 10, 0.5),
                self.candidate(2, 10, 0.5), self.candidate(4, 10, 0.4),
                self.candidate(5, 20, 0.5), self.candidate(6, 20, 0.7),
                self.candidate(7, 25, 0.6), self.candidate(1, 0, None)]
        original = deepcopy(rows)
        self.assertEqual([r["target_units"] for r in pareto_frontier(rows)],
                         [2, 3, 6, 8])
        self.assertEqual(rows, original)
        self.assertEqual(pareto_frontier([]), [])

    def test_frontier_matches_brute_force_dominance(self):
        rng = random.Random(17)
        for _ in range(40):
            rows = [self.candidate(i, rng.randrange(5), rng.choice([None, 0, .5, 1]))
                    for i in range(25)]
            valid = [r for r in rows if r["metrics"]["aggregate_fill_rate"] is not None]
            def dominates(a, b):
                ac, af = a["metrics"]["mean_cost_cents"], a["metrics"]["aggregate_fill_rate"]
                bc, bf = b["metrics"]["mean_cost_cents"], b["metrics"]["aggregate_fill_rate"]
                return ac <= bc and af >= bf and (ac < bc or af > bf)
            expected = {b["target_units"] for b in valid
                        if not any(dominates(a, b) for a in valid)}
            self.assertEqual({r["target_units"] for r in pareto_frontier(rows)}, expected)

    def test_validation(self):
        for targets, kwargs in [
            ([], {}), ([1, 1], {}), ([-1], {}), ([True], {}),
            ([1], {"episodes": 1}), ([1], {"service_target": float("nan")}),
            ([1], {"service_target": float("inf")}),
            ([1], {"service_target": float("-inf")}),
            ([1], {"service_target": 10**1000}),
            ([1], {"service_target": True}),
            ([1], {"tuning_seed": 10, "test_seed": 11, "episodes": 2}),
            ([1], {"tuning_seed": -1}), (list(range(501)), {}),
        ]:
            with self.subTest(targets=targets, kwargs=kwargs):
                with self.assertRaises(ValueError):
                    optimize_targets(Config(), targets, **kwargs)
        with self.assertRaises(ValueError):
            optimize_targets(Config(horizon=1000, lead_time=100), [1, 2], episodes=100)

    def test_native_backend_batches_without_changing_reports(self):
        config = Config(horizon=4)
        kwargs = dict(episodes=5, tuning_seed=10, test_seed=20, service_target=0)
        reference = optimize_targets(config, [0, 16], **kwargs)
        def replay(kernel, config, target, seeds, *, workers):
            return evaluate_policy(config, order_up_to(config, target), seeds)["episodes"]
        with patch("src.policy_optimization.MAX_PERIODS", 8), patch(
            "src.policy_optimization.replay_batch", side_effect=replay
        ) as native:
            actual = optimize_targets(config, [0, 16], kernel="kernel", workers=4, **kwargs)
        self.assertEqual(actual, dict(reference, backend="rust_replay", workers=4))
        self.assertEqual([list(c.args[3]) for c in native.call_args_list],
                         [[10, 11], [12, 13], [14]] * 2 + [[20, 21], [22, 23], [24]])
        self.assertTrue(all(c.kwargs["workers"] == 4 for c in native.call_args_list))

    def test_native_report_parity(self):
        path = os.environ.get("INVENTORY_KERNEL")
        if not path:
            if os.environ.get("REQUIRE_INTEGRATIONS") == "1":
                self.fail("INVENTORY_KERNEL missing in required integration run")
            self.skipTest("Rust executable unavailable")
        for config in (Config(), Config(supplier_fill_prob=0.4, lead_time=3),
                       Config(max_demand=0), Config(initial_stock=0)):
            kwargs = dict(episodes=12, service_target=0.5)
            targets = [0] if config.initial_stock == 0 else [0, 16, 32]
            reference = optimize_targets(config, targets, **kwargs)
            for workers in (1, 4, 64):
                native = optimize_targets(config, targets, kernel=Path(path),
                                          workers=workers, **kwargs)
                self.assertEqual(native, dict(reference, backend="rust_replay", workers=workers))

    def test_invalid_workers_and_missing_kernel(self):
        for args in ({"workers": 2}, {"workers": 0}, {"workers": True},
                     {"kernel": "unused", "workers": 65}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                optimize_targets(Config(), [1], **args)
        with patch("src.policy_optimization.replay_batch", side_effect=OSError("missing")):
            with self.assertRaises(OSError):
                optimize_targets(Config(), [1], kernel="missing", episodes=2)
        result = subprocess.run([sys.executable, "-m", "src.policy_optimization",
                                 "--kernel", "missing-native-optimizer-executable",
                                 "--target-max", "0", "--episodes", "2"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)

    def test_adjacent_seed_ranges_allowed(self):
        report = optimize_targets(Config(), [10], service_target=0, episodes=3,
                                  tuning_seed=0, test_seed=3)
        self.assertIsNotNone(report["held_out"])


if __name__ == "__main__":
    unittest.main()
