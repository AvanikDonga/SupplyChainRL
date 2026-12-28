"""Check the research profile and run manifest without training dependencies."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.budget_policy_eval import compare_baselines
from src.budget_rl import action_catalog, project_action
from src.budget_rl_study import run_study, study_input, study_plan
from src.multi_sku_inventory import MultiSKUInventory, skus_from_json


class BudgetStudyTests(unittest.TestCase):
    def test_fixed_profiles_and_input_hash(self):
        preview, research = study_plan("preview"), study_plan("research")
        self.assertEqual(preview["input"], research["input"])
        self.assertEqual(preview["input_sha256"], research["input_sha256"])
        encoded = json.dumps(study_input(), sort_keys=True, separators=(",", ":"), allow_nan=False)
        self.assertEqual(preview["input_sha256"], hashlib.sha256(encoded.encode()).hexdigest())
        self.assertEqual(preview["requested_total_timesteps"], 4096)
        self.assertEqual(research["requested_total_timesteps"], 81920)
        self.assertFalse(set(preview["input"]["train_seeds"]) & set(preview["input"]["eval_seeds"]))
        self.assertEqual(len(preview["input"]["actions"]), 27)
        preview["input"]["skus"][0]["config"]["horizon"] = 1
        self.assertEqual(study_input()["skus"][0]["config"]["horizon"], 30)
        with self.assertRaises(ValueError):
            study_plan("other")

    def test_scenario_budget_and_baselines(self):
        data = study_input()
        skus = skus_from_json(data["skus"])
        caps = dict(daily_budget_cents=data["daily_budget_cents"],
                    episode_budget_cents=data["episode_budget_cents"])
        catalog = action_catalog(skus, data["actions"])
        core = MultiSKUInventory(skus, **caps, seed=data["train_seeds"][0])
        total = 0
        for day in range(30):
            row = core.step(project_action(skus, core.observation(), catalog[-1]))
            self.assertLessEqual(row.purchase_spend_cents, caps["daily_budget_cents"])
            total += row.purchase_spend_cents
            self.assertLessEqual(total, caps["episode_budget_cents"])
        self.assertTrue(core.done)
        report = compare_baselines(skus, data["targets"], **caps, seeds=tuple(data["eval_seeds"]))
        for policy in report["policies"].values():
            self.assertEqual(len(policy["episodes"]), 40)
            self.assertEqual(policy["total_demand"], report["policies"]["no_order"]["total_demand"])
            for row in policy["episodes"]:
                self.assertLessEqual(row["purchase_spend_cents"], caps["episode_budget_cents"])

    def test_manifest_only_after_success(self):
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "study"
            def benchmark_stub(data, directory, *, agent_seeds, timesteps):
                self.assertEqual(data, study_input())
                self.assertEqual(agent_seeds, (42, 43))
                directory.mkdir()
                summary = {"algorithms": {
                    name: {"runs": [{"actual_timesteps": timesteps} for _ in agent_seeds]}
                    for name in ("dqn", "ppo")}}
                (directory / "summary.json").write_text(json.dumps(summary))
                return summary
            with patch("src.budget_rl_study.benchmark", side_effect=benchmark_stub):
                manifest = run_study("preview", output)
            self.assertEqual(json.loads((output / "manifest.json").read_text()), manifest)
            self.assertEqual(manifest["actual_total_timesteps"], 4096)
            self.assertTrue((output / manifest["summary"]).is_file())
            with patch("src.budget_rl_study.benchmark", side_effect=RuntimeError("failed")):
                with self.assertRaises(RuntimeError):
                    run_study("preview", Path(root) / "failed")
            self.assertFalse((Path(root) / "failed" / "manifest.json").exists())
