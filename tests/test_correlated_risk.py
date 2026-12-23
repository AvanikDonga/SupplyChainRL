import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from src.correlated_risk import FixedSKU, compare_supplier_risk, from_json
from src.inventory import Config, Inventory
from src.native_replay import scenario_trace
from src.policy_eval import order_up_to


class ExogenousReplayTests(unittest.TestCase):
    def test_replay_matches_original_seeded_transition(self):
        config = Config(horizon=12)
        random_env, replay = Inventory(config, 123), Inventory(config, 456)
        policy = order_up_to(config, 18)
        for full, demand in scenario_trace(config, 123):
            action = policy(random_env.observation())
            self.assertEqual(random_env.step(action),
                             replay.step_with_outcome(action, full=bool(full), demand=demand))

    def test_invalid_outcome_does_not_mutate_state(self):
        env = Inventory(Config(horizon=2))
        initial = env.observation()
        for kwargs in ({"full": 1, "demand": 0}, {"full": True, "demand": 9},
                       {"full": True, "demand": -1}):
            with self.assertRaises(ValueError):
                env.step_with_outcome(1, **kwargs)
            self.assertEqual(env.observation(), initial)
        self.assertEqual(env.step_with_outcome(3, full=False, demand=0)[3]["received"], 0)
        self.assertTrue(env.step_with_outcome(1, full=True, demand=0)[2])
        with self.assertRaises(RuntimeError):
            env.step_with_outcome(0, full=True, demand=0)


class CorrelatedRiskTests(unittest.TestCase):
    def setUp(self):
        self.skus = [FixedSKU("A", Config(horizon=10, supplier_fill_prob=0.5), 15),
                     FixedSKU("B", Config(horizon=10, supplier_fill_prob=0.5), 15)]

    def test_zero_coupling_identical(self):
        result = compare_supplier_risk(self.skus, coupling=0, episodes=15, seed=12)
        self.assertEqual(result["scenarios"]["coupled"], result["scenarios"]["independent"])
        self.assertEqual(result["paired_cost"]["mean_coupled_minus_independent_cents"], 0)
        self.assertEqual(result["observed_shared_signal_fraction"], 0)

    def test_shared_signals_preserve_marginals_and_raise_joint_signal_rate(self):
        # Fixed seed and sufficient periods; tolerance avoids requiring exact sample marginals.
        result = compare_supplier_risk(self.skus, coupling=1, episodes=200, seed=52)
        ref, alt = (result["scenarios"][mode] for mode in ("independent", "coupled"))
        self.assertEqual(result["observed_shared_signal_fraction"], 1)
        self.assertEqual(alt["skus"][0]["full_fill_signal_fraction"],
                         alt["skus"][1]["full_fill_signal_fraction"])
        for scenario in (ref, alt):
            for sku in scenario["skus"]:
                self.assertAlmostEqual(sku["full_fill_signal_fraction"], 0.5, delta=0.05)
        self.assertAlmostEqual(ref["multiple_half_fill_signal_period_fraction"], 0.25, delta=0.05)
        self.assertAlmostEqual(alt["multiple_half_fill_signal_period_fraction"], 0.5, delta=0.05)

    def test_seeded_order_invariance_and_paired_accounting(self):
        kw = {"coupling": 0.6, "episodes": 15, "seed": 82}
        result = compare_supplier_risk(self.skus, **kw)
        self.assertEqual(result, compare_supplier_risk(list(reversed(self.skus)), **kw))
        ref, alt = (result["scenarios"][mode] for mode in ("independent", "coupled"))
        for scenario in (ref, alt):
            self.assertAlmostEqual(scenario["portfolio_metrics"]["mean_cost_cents"],
                                   sum(sku["metrics"]["mean_cost_cents"] for sku in scenario["skus"]))
            self.assertEqual(scenario["portfolio_metrics"]["total_lost_units"],
                             sum(sku["metrics"]["total_lost_units"] for sku in scenario["skus"]))
            self.assertEqual(scenario["joint_service"]["eligible_episodes"], 15)
        self.assertAlmostEqual(result["paired_cost"]["mean_coupled_minus_independent_cents"],
                               alt["portfolio_metrics"]["mean_cost_cents"] -
                               ref["portfolio_metrics"]["mean_cost_cents"])
        self.assertEqual(result["paired_cost"]["matched_episodes"], 15)
        self.assertEqual(ref, compare_supplier_risk(self.skus, coupling=0, episodes=15, seed=82)
                         ["scenarios"]["independent"])

    def test_undefined_joint_service_and_degenerate_signals(self):
        skus = [FixedSKU("A", Config(max_demand=0, supplier_fill_prob=0), 0),
                FixedSKU("B", Config(max_demand=0, supplier_fill_prob=1), 0)]
        result = compare_supplier_risk(skus, coupling=1, episodes=3)
        for scenario in result["scenarios"].values():
            self.assertEqual(scenario["joint_service"]["eligible_episodes"], 0)
            self.assertIsNone(scenario["joint_service"]["any_sku_below_floor_probability"])
            self.assertIsNone(scenario["portfolio_metrics"]["aggregate_fill_rate"])
            self.assertEqual(scenario["skus"][0]["full_fill_signal_fraction"], 0)
            self.assertEqual(scenario["skus"][1]["full_fill_signal_fraction"], 1)
            self.assertEqual(scenario["multiple_half_fill_signal_period_fraction"], 0)

    def test_validation(self):
        for kw in ({"coupling": float("nan")}, {"coupling": True}, {"coupling": 1.1},
                   {"seed": -1}, {"seed": 2**63-1}, {"episodes": 1},
                   {"portfolio_service_target": -0.1}):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                compare_supplier_risk(self.skus, **kw)
        for skus in (self.skus[:1], self.skus[:1]*2,
                     [self.skus[0], FixedSKU("C", Config(horizon=11), 10)],
                     [FixedSKU("A", Config(horizon=1000, lead_time=100), 10),
                      FixedSKU("B", Config(horizon=1000, lead_time=100), 10)]):
            with self.assertRaises(ValueError):
                compare_supplier_risk(skus)
        for invalid in ({}, {"skus": []}, {"skus": [{"sku_id":"A","target":1,"unexpected":2}]*2}):
            with self.assertRaises(ValueError):
                from_json(invalid)

    def test_cli_and_json_parity(self):
        spec = {"skus": [{"sku_id": "A", "target": 12}, {"sku_id": "B", "target": 13}],
                "episodes": 3, "seed": 10}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scenario.json"
            path.write_text(json.dumps(spec), encoding="utf-8")
            cmd = [sys.executable, "-m", "src.correlated_risk", "--input", str(path)]
            result = subprocess.run(cmd, capture_output=True, check=True)
            self.assertEqual(json.loads(result.stdout), from_json(spec))
            path.write_text('[' * 1500 + ']' * 1500, encoding="utf-8")
            result = subprocess.run(cmd, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn(b"Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
