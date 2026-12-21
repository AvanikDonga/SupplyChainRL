from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest

from src.inventory import Config
from src.policy_eval import order_up_to
from src.learned_stress import evaluate_stress, stress_scenarios, _load_metadata
from src.experiment_registry import save_report, load_report, policy_metrics


class LearnedStressTests(unittest.TestCase):
    def test_matched_scenarios_and_registry(self):
        config = Config()
        # Deterministic test double of a learned policy; not a trained model.
        policy = order_up_to(config, 16)
        report = evaluate_stress(config, {"dqn": policy, "ppo": policy}, episodes=4,
                                 seed=100, bootstrap_samples=10)
        self.assertEqual(len(report["scenarios"]), 5)
        self.assertEqual(report["scenarios"]["demand_surge"]["config"]["max_demand"], 12)
        for scenario in report["scenarios"].values():
            self.assertEqual(set(scenario["policies"]),
                             {"dqn", "ppo", "no_order", "nominal_target", "buffered_target"})
            for rows in scenario["episodes"].values():
                self.assertEqual([r["seed"] for r in rows], list(range(100, 104)))
            self.assertEqual(scenario["learned_vs_nominal"]["dqn"]["mean_candidate_minus_reference_cents"], 0)
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "stress.sqlite3"
            run_id = save_report(db, report)
            self.assertEqual(load_report(db, run_id), report)
            self.assertEqual(len(policy_metrics(db, run_id)), 25)

    def test_stress_preserves_shape(self):
        config = Config(lead_time=4, max_order=12)
        for scenario in stress_scenarios(config).values():
            self.assertEqual(scenario.lead_time, config.lead_time)
            self.assertEqual(scenario.max_order, config.max_order)

    def test_metadata_overlap_and_algorithm(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / "results.json").write_text(json.dumps({
                "algorithm": "dqn", "train_seed": 42, "eval_seeds": [100, 101],
                "actual_timesteps": 128, "config": asdict(Config())}))
            for algorithm, seed in (("ppo", 200), ("dqn", 42), ("dqn", 99)):
                with self.subTest(algorithm=algorithm, seed=seed), self.assertRaises(ValueError):
                    _load_metadata(path, algorithm, seed, 2)
            self.assertEqual(_load_metadata(path, "dqn", 200, 2)[0], Config())

    def test_invalid_settings(self):
        for params in ({"episodes": 1}, {"seed": -1}, {"bootstrap_samples": 0},
                       {"service_target": float("nan")}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                evaluate_stress(Config(), {"dqn": lambda _: 0}, **params)
