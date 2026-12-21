import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest

from src.train_rl import train_and_evaluate
from src.experiment_registry import save_report, load_report, policy_metrics


REQUIRE_TRAINING = os.getenv("REQUIRE_TRAINING") == "1"


class TrainingSmokeTests(unittest.TestCase):
    def test_rejects_invalid_settings_before_dependency_import(self):
        for kwargs in (dict(timesteps=0), dict(seed=2, eval_start=2),
                       dict(episodes=0), dict(eval_start=-1)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                train_and_evaluate("dqn", Path("unused"), **kwargs)

    @unittest.skipUnless(REQUIRE_TRAINING or importlib.util.find_spec("stable_baselines3"),
                         "Stable-Baselines3 not installed")
    def test_multi_seed_benchmark_runs_real_training(self):
        from src.research_study import run_study

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "study"
            study = run_study(path, "smoke", checkpoint_mode="validation_best",
                              evaluation_set="checkpoint_test")
            self.assertEqual(study["model_count"], 4)
            self.assertEqual(len(study["stress_metrics"]), 100)
            summary = json.loads((path / study["training_summary"]).read_text())
            self.assertEqual(summary["train_seeds"], [11, 22])
            for algorithm, stats in summary["algorithms"].items():
                self.assertEqual(len(stats["runs"]), 2)
                self.assertIsNotNone(stats["mean_cost_cents"]["sample_std"])
                for row in stats["runs"]:
                    report = path / "training" / row["report"]
                    self.assertTrue(report.with_name("model.zip").is_file())
                    run = json.loads(report.read_text())
                    self.assertEqual(run["eval_seeds"], summary["eval_seeds"])
                    self.assertEqual(run["train_seed"], row["train_seed"])
                    self.assertEqual(run["algorithm"], algorithm)
                    self.assertGreaterEqual(run["actual_timesteps"], 128)
                    diag = run["diagnostics"]
                    self.assertEqual(diag["validation_seeds"], [800000, 800001])
                    self.assertEqual([r["timesteps"] for r in diag["curve"]], [0, 64, 128])
                    self.assertEqual(diag["curve"][-1]["phase"], "final")
                    from src.checkpoint_selection import selection_key
                    winner = min(diag["curve"][1:], key=selection_key)
                    sel = run["checkpoint_selection"]
                    self.assertEqual(sel["mode"], "validation_best")
                    self.assertEqual(sel["checkpoint_timesteps"], winner["timesteps"])
                    self.assertEqual(row["checkpoint_timesteps"], winner["timesteps"])
                    self.assertTrue(report.with_name("last_model.zip").is_file())
                    self.assertFalse(report.with_name("candidate.zip").exists())
                    for point in diag["curve"]:
                        self.assertEqual(sum(point["action_counts"].values()), point["periods"])
                        self.assertAlmostEqual(sum(point["mean_episode_cost_components_cents"].values()),
                                               point["mean_episode_cost_cents"])

            db = Path(temp) / "stress.sqlite3"
            for relative in study["stress_reports"]:
                report = json.loads((path / relative).read_text())
                self.assertEqual(set(report["checkpoints"]), {"dqn", "ppo"})
                self.assertEqual(len(report["scenarios"]), 5)
                for metadata in report["checkpoints"].values():
                    self.assertEqual(metadata["checkpoint_selection"]["mode"], "validation_best")
                run_id = save_report(db, report)
                self.assertEqual(load_report(db, run_id), report)
                self.assertEqual(len(policy_metrics(db, run_id)), 25)

    @unittest.skipUnless(REQUIRE_TRAINING or importlib.util.find_spec("stable_baselines3"),
                         "Stable-Baselines3 not installed")
    def test_both_algorithms_train_save_and_evaluate(self):
        self.assertIsNotNone(importlib.util.find_spec("stable_baselines3"),
                             "CI requires Stable-Baselines3")
        from stable_baselines3 import DQN, PPO
        import numpy as np
        from src.inventory import Config, Inventory

        with tempfile.TemporaryDirectory() as temp:
            for algorithm, cls in [("dqn", DQN), ("ppo", PPO)]:
                with self.subTest(algorithm=algorithm):
                    path = Path(temp) / algorithm
                    result = train_and_evaluate(algorithm, path, timesteps=128, episodes=2,
                                                training_variant="scaled_reward")
                    self.assertEqual(result["training_variant"], "scaled_reward")
                    self.assertEqual(result["reward_divisor"], 100)
                    self.assertGreaterEqual(result["actual_timesteps"], 128)
                    self.assertEqual(set(result["evaluation"]), {"no_order", "order_up_to", algorithm})
                    self.assertTrue((path / "model.zip").is_file())
                    self.assertEqual(json.loads((path / "results.json").read_text()), result)
                    db = Path(temp) / "experiments.sqlite3"
                    run_id = save_report(db, result)
                    self.assertEqual(load_report(db, run_id), result)
                    self.assertEqual({r["policy"] for r in policy_metrics(db, run_id)},
                                     {"no_order", "order_up_to", algorithm})
                    model = cls.load(str(path / "model.zip"), device="cpu")
                    action, _ = model.predict(
                        np.asarray(Inventory(Config(), 100_000).observation(), dtype=np.float32),
                        deterministic=True)
                    self.assertIn(int(action.item()), range(Config().max_order + 1))
            from src.learned_stress import run_checkpoints
            stress = run_checkpoints({a: Path(temp) / a for a in ("dqn", "ppo")},
                                     episodes=2, bootstrap_samples=5)
            for metadata in stress["checkpoints"].values():
                self.assertEqual(metadata["training_variant"], "scaled_reward")
                self.assertEqual(metadata["reward_divisor"], 100)

    @unittest.skipUnless(REQUIRE_TRAINING or importlib.util.find_spec("stable_baselines3"),
                         "Stable-Baselines3 not installed")
    def test_normalized_checkpoints_predict_with_frozen_training_scale(self):
        from stable_baselines3 import DQN, PPO
        from src.gym_inventory import InventoryEnv
        from src.inventory import Config
        from src.learned_stress import run_checkpoints, stress_scenarios
        from src.policy_eval import evaluate_policy

        config = Config()
        with tempfile.TemporaryDirectory() as temp:
            paths = {a: Path(temp) / a for a in ("dqn", "ppo")}
            env = InventoryEnv(config, training_variant="normalized_observation")
            try:
                for algorithm in paths:
                    report = train_and_evaluate(
                        algorithm, paths[algorithm], timesteps=128, episodes=2,
                        training_variant="normalized_observation", diagnostic_interval=64,
                        validation_episodes=2, checkpoint_mode="validation_best")
                    self.assertEqual(report["observation_encoding"], "bounds_v1")
                    self.assertEqual(report["reward_divisor"], 1)
                stress = run_checkpoints(paths, episodes=3, bootstrap_samples=5)
                for algorithm, cls in (("dqn", DQN), ("ppo", PPO)):
                    model = cls.load(str(paths[algorithm] / "model.zip"), device="cpu")
                    self.assertEqual(model.observation_space, env.observation_space)
                    self.assertEqual(stress["checkpoints"][algorithm]["observation_encoding"], "bounds_v1")

                    def policy(obs):
                        action, _ = model.predict(env.encode(obs), deterministic=True)
                        return int(action.item())

                    report = json.loads((paths[algorithm] / "results.json").read_text())
                    self.assertEqual(report["evaluation"][algorithm],
                                     evaluate_policy(config, policy, report["eval_seeds"]))
                    for name, scenario in stress_scenarios(config).items():
                        expected = evaluate_policy(scenario, policy, range(200_000, 200_003))
                        self.assertEqual(stress["scenarios"][name]["episodes"][algorithm],
                                         expected["episodes"])
                # A report cannot relabel a normalized checkpoint as raw.
                metadata = paths["dqn"] / "results.json"
                report = json.loads(metadata.read_text())
                report["training_variant"] = "baseline"
                report["observation_encoding"] = "raw_v1"
                metadata.write_text(json.dumps(report))
                with self.assertRaisesRegex(ValueError, "checkpoint spaces"):
                    run_checkpoints(paths, episodes=2, bootstrap_samples=5)
            finally:
                env.close()


if __name__ == "__main__":
    unittest.main()
