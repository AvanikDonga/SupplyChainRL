"""Validate repeated agent runs and scenario-paired benchmark arithmetic."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.budget_rl_benchmark import benchmark, _stats
from src.budget_policy_eval import compare_baselines
from src.multi_sku_inventory import skus_from_json

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/budget-rl-training.json"
TRAINING = (os.getenv("REQUIRE_TRAINING") == "1"
            or importlib.util.find_spec("stable_baselines3") is not None)


MASKED_TRAINING = (os.getenv("REQUIRE_MASKED_TRAINING") == "1"
                   or importlib.util.find_spec("sb3_contrib") is not None)


class BudgetBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(EXAMPLE.read_text())
        self.data["train_seeds"] = [7, 8]
        self.data["eval_seeds"] = [90, 91]

    def test_statistics_and_nulls(self):
        self.assertEqual(_stats([None, None]), {"mean": None, "sample_std": None, "defined_runs": 0})
        self.assertEqual(_stats([None, 0.5]), {"mean": 0.5, "sample_std": None, "defined_runs": 1})
        self.assertEqual(_stats([1, 3])["mean"], 2)
        self.assertAlmostEqual(_stats([1, 3])["sample_std"], 2**0.5)

    def test_invalid_parameters_do_not_create_output(self):
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "run"
            for seeds, steps in (((1,), 128), ((1, 1), 128), ((True, 2), 128),
                                 ((1, 2, 3, 4, 5), 100_000), ((1, 2), 127)):
                with self.subTest(seeds=seeds, steps=steps), self.assertRaises(ValueError):
                    benchmark(self.data, output, agent_seeds=seeds, timesteps=steps)
                self.assertFalse(output.exists())

    def fake_trainer(self, data, output, *, algorithm, timesteps, agent_seed):
        policies = compare_baselines(skus_from_json(data["skus"]), data["targets"],
                                     daily_budget_cents=data["daily_budget_cents"],
                                     episode_budget_cents=data["episode_budget_cents"],
                                     seeds=tuple(data["eval_seeds"]))["policies"]
        # Deterministic fixture: each learned policy mimics an existing heuristic.
        reference = policies["no_order" if algorithm == "dqn" else "order_up_to"]
        learned = {**reference, "episodes": [{**row, "projected_steps": agent_seed}
                                              for row in reference["episodes"]]}
        if algorithm == "maskable_ppo":
            learned["episodes"] = [{**row, "available_action_counts": [2, 1, 2, 1]}
                                   for row in learned["episodes"]]
        output.mkdir(parents=True)
        result = {"evaluation": {**policies, algorithm: learned}, "actual_timesteps": timesteps,
                  "train_seeds": data["train_seeds"], "eval_seeds": data["eval_seeds"]}
        if algorithm == "maskable_ppo":
            result["action_masking"] = "canonical_projected_orders_v1"
        (output / "results.json").write_text(json.dumps(result))
        return result

    def test_matched_summary(self):
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "run"
            with patch("src.budget_rl_benchmark.train_and_evaluate", side_effect=self.fake_trainer) as train:
                report = benchmark(self.data, output, agent_seeds=(1, 2), timesteps=128)
            self.assertEqual(train.call_count, 4)
            self.assertEqual(report["schema_version"], 1)
            self.assertNotIn("action_masking", report)
            self.assertEqual(json.loads((output / "summary.json").read_text()), report)
            self.assertEqual(report["eval_seeds"], [90, 91])
            delta = report["baselines"]["order_up_to"]["mean_cost_cents"] - report["baselines"]["no_order"]["mean_cost_cents"]
            self.assertAlmostEqual(report["paired_agent_seed_cost_comparison"]["ppo_minus_dqn_mean_cost_cents"]["mean"], delta)
            for algorithm, summary in report["algorithms"].items():
                self.assertEqual([row["agent_seed"] for row in summary["runs"]], [1, 2])
                self.assertEqual(summary["mean_projected_steps"]["mean"], 1.5)
                for row in summary["runs"]:
                    self.assertTrue((output / row["report"]).is_file())
                    self.assertEqual(row["paired_cost_delta_vs_baselines_cents"]["no_order"], 0 if algorithm == "dqn" else delta)
            with self.assertRaises(FileExistsError):
                benchmark(self.data, output, agent_seeds=(1, 2), timesteps=128)

    def test_reject_changed_baseline(self):
        def changed(data, output, **kwargs):
            result = self.fake_trainer(data, output, **kwargs)
            if kwargs["agent_seed"] == 2:
                result["evaluation"]["no_order"]["mean_cost_cents"] += 1
            return result
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "run"
            with patch("src.budget_rl_benchmark.train_and_evaluate", side_effect=changed):
                with self.assertRaisesRegex(RuntimeError, "mismatch"):
                    benchmark(self.data, output, agent_seeds=(1, 2), timesteps=128)
            self.assertFalse((output / "summary.json").exists())

    @unittest.skipUnless(TRAINING, "SB3 optional")
    def test_real_repeated_training(self):
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "run"
            result = benchmark(self.data, output, agent_seeds=(42, 43), timesteps=128)
            for algorithm in ("dqn", "ppo"):
                summary = result["algorithms"][algorithm]
                self.assertEqual(summary["mean_cost_cents"]["defined_runs"], 2)
                for run in summary["runs"]:
                    report = output / run["report"]
                    self.assertTrue(report.with_name("model.zip").is_file())
                    self.assertGreaterEqual(run["actual_timesteps"], 128)

    def test_masked_comparison_summary_and_step_budget(self):
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "masked"
            for settings in ({"agent_seeds": (1, 2), "timesteps": 129},
                             {"agent_seeds": (1, 2, 3, 4, 5), "timesteps": 40960}):
                with self.assertRaises(ValueError):
                    benchmark(self.data, output, include_maskable_ppo=True, **settings)
                self.assertFalse(output.exists())
            with patch("src.budget_rl_benchmark.train_and_evaluate", side_effect=self.fake_trainer) as train:
                report = benchmark(self.data, output, agent_seeds=(1, 2), timesteps=128,
                                   include_maskable_ppo=True)
            self.assertEqual(train.call_count, 6)
            self.assertEqual(json.loads((output / "summary.json").read_text()), report)
            self.assertEqual(report["schema_version"], 2)
            self.assertEqual(report["action_masking"], "canonical_projected_orders_v1")
            self.assertEqual(set(report["algorithms"]), {"dqn", "ppo", "maskable_ppo"})
            comparison = report["paired_agent_seed_cost_comparison"]
            self.assertEqual(comparison["maskable_ppo_minus_ppo_mean_cost_cents"]["mean"], 0)
            self.assertEqual(comparison["maskable_ppo_minus_dqn_mean_cost_cents"],
                             comparison["ppo_minus_dqn_mean_cost_cents"])
            for summary in report["algorithms"].values():
                self.assertEqual(summary["projected_step_rate"]["mean"], 1.5 / 4)
                self.assertAlmostEqual(summary["episode_budget_utilization"]["mean"],
                                       summary["mean_purchase_spend_cents"]["mean"] / 41)
            self.assertEqual(report["algorithms"]["maskable_ppo"]["mean_available_actions"]["mean"], 1.5)
            self.assertNotIn("mean_available_actions", report["algorithms"]["ppo"])

    def test_masked_comparison_rejects_missing_mask_provenance(self):
        def changed(data, output, **kwargs):
            result = self.fake_trainer(data, output, **kwargs)
            result.pop("action_masking", None)
            return result
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "bad"
            with patch("src.budget_rl_benchmark.train_and_evaluate", side_effect=changed):
                with self.assertRaisesRegex(RuntimeError, "mask provenance"):
                    benchmark(self.data, output, agent_seeds=(1, 2), timesteps=128,
                              include_maskable_ppo=True)
            self.assertFalse((output / "summary.json").exists())

    @unittest.skipUnless(MASKED_TRAINING, "SB3 Contrib optional")
    def test_real_masked_comparison(self):
        self.data["train_seeds"] = [3110100, 3110101]
        self.data["eval_seeds"] = [3110200, 3110201]
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "masked"
            result = benchmark(self.data, output, agent_seeds=(42, 43), timesteps=128,
                               include_maskable_ppo=True)
            for algorithm, summary in result["algorithms"].items():
                self.assertEqual(summary["mean_cost_cents"]["defined_runs"], 2)
                for run in summary["runs"]:
                    self.assertEqual(run["actual_timesteps"], 128)
                    self.assertTrue((output / run["report"]).with_name("model.zip").is_file())
                    self.assertTrue(0 <= run["projected_step_rate"] <= 1)
                    self.assertTrue(0 <= run["episode_budget_utilization"] <= 1)
                    if algorithm == "maskable_ppo":
                        self.assertTrue(1 <= run["mean_available_actions"] <= len(self.data["actions"]))
