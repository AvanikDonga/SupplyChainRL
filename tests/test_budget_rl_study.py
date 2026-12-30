"""Check the research profile and run manifest without training dependencies."""
import hashlib
import json
import importlib.util
import os
import shutil
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.budget_policy_eval import compare_baselines
from src.budget_rl import action_catalog, project_action, train_and_evaluate
from src.budget_rl_study import run_study, study_input, study_plan
from src.multi_sku_inventory import MultiSKUInventory, skus_from_json


class BudgetStudyTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "POSIX bash required")
    def test_installer_rejects_invalid_environment_paths_before_setup(self):
        script = Path(__file__).resolve().parents[1] / "scripts/install_budget_study_env.sh"
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            (directory / "existing").mkdir()
            (directory / "file").touch()
            (directory / "link").symlink_to(directory / "missing")
            for args in ([], [""], ["existing"], ["file"], ["link"], ["one", "two"]):
                with self.subTest(args=args):
                    result = subprocess.run(
                        [shutil.which("bash"), str(script), *args],
                        cwd=root, env={**os.environ, "PATH": ""}, capture_output=True,
                        text=True, timeout=5,
                    )
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("NEW_VENV_PATH", result.stderr)
            self.assertEqual({p.name for p in directory.iterdir()}, {"existing", "file", "link"})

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

    def test_controlled_variants_and_disjoint_evaluation_splits(self):
        original = study_plan("preview")
        self.assertEqual(original["input_sha256"],
                         "d7eba5276017f8526f9355d339c690df505f35777ac5712449e47af20312556c")
        pools = []
        for split in ("catalog_validation", "catalog_test"):
            full = study_plan("preview", evaluation_set=split)
            affordable = study_plan("preview", action_variant="affordable", evaluation_set=split)
            self.assertEqual(full["action_catalog_size"], 27)
            self.assertEqual(affordable["action_catalog_size"], 11)
            self.assertNotEqual(full["input_sha256"], affordable["input_sha256"])
            self.assertEqual({k: v for k, v in full["input"].items() if k != "actions"},
                             {k: v for k, v in affordable["input"].items() if k != "actions"})
            self.assertEqual(full["agent_seeds"], affordable["agent_seeds"])
            self.assertEqual(full["requested_total_timesteps"], affordable["requested_total_timesteps"])
            pools.append(set(full["input"]["eval_seeds"]))
        pools.extend([set(original["input"]["eval_seeds"]), set(original["input"]["train_seeds"])])
        for i, pool in enumerate(pools):
            for other in pools[i + 1:]:
                self.assertFalse(pool & other)
        with self.assertRaisesRegex(ValueError, "fresh evaluation set"):
            study_plan("preview", action_variant="affordable")
        for settings in ({"action_variant": "unknown"}, {"evaluation_set": "unknown"}):
            with self.assertRaises(ValueError):
                study_plan("preview", **settings)

    def test_filtered_catalog_keeps_dynamic_projection(self):
        data = study_input(action_variant="affordable", evaluation_set="catalog_validation")
        skus = skus_from_json(data["skus"])
        catalog = action_catalog(skus, data["actions"])
        caps = dict(daily_budget_cents=data["daily_budget_cents"],
                    episode_budget_cents=data["episode_budget_cents"])
        core = MultiSKUInventory(skus, **caps, seed=data["train_seeds"][0])
        self.assertIn((0, 0, 0), catalog)
        for request in catalog:
            self.assertEqual(tuple(project_action(skus, core.observation(), request).values()), request)
        changed = False
        total = 0
        while not core.done:
            request = catalog[-1]
            orders = project_action(skus, core.observation(), request)
            changed |= tuple(orders.values()) != request
            day = core.step(orders)
            total += day.purchase_spend_cents
            self.assertLessEqual(day.purchase_spend_cents, caps["daily_budget_cents"])
            self.assertLessEqual(total, caps["episode_budget_cents"])
        self.assertTrue(changed)

    @unittest.skipUnless(os.getenv("REQUIRE_TRAINING") == "1"
                         or importlib.util.find_spec("stable_baselines3") is not None,
                         "SB3 optional")
    def test_affordable_catalog_training_smoke(self):
        data = study_input(action_variant="affordable", evaluation_set="catalog_validation")
        data["train_seeds"] = data["train_seeds"][:2]
        data["eval_seeds"] = data["eval_seeds"][:2]
        with tempfile.TemporaryDirectory() as root:
            for algorithm in ("dqn", "ppo"):
                with self.subTest(algorithm=algorithm):
                    report = train_and_evaluate(data, Path(root) / algorithm,
                                                algorithm=algorithm, timesteps=128)
                    self.assertEqual(len(report["action_catalog"]), 11)
                    self.assertEqual(report["eval_seeds"], data["eval_seeds"])
                    for row in report["evaluation"][algorithm]["episodes"]:
                        self.assertLessEqual(row["purchase_spend_cents"], data["episode_budget_cents"])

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

    def test_variant_manifest_records_exact_input(self):
        settings = dict(action_variant="affordable", evaluation_set="catalog_validation")
        plan = study_plan("preview", **settings)
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "variant"
            def benchmark_stub(data, directory, *, agent_seeds, timesteps):
                self.assertEqual(data, plan["input"])
                self.assertEqual(agent_seeds, (42, 43))
                self.assertEqual(timesteps, 1024)
                directory.mkdir()
                (directory / "summary.json").write_text("{}")
                return {"algorithms": {"dqn": {"runs": [{"actual_timesteps": 1024}] * 2},
                                       "ppo": {"runs": [{"actual_timesteps": 1024}] * 2}}}
            with patch("src.budget_rl_study.benchmark", side_effect=benchmark_stub):
                manifest = run_study("preview", output, **settings)
            self.assertEqual(json.loads((output / "manifest.json").read_text()), manifest)
            self.assertEqual({k: manifest[k] for k in plan}, plan)
            self.assertEqual(manifest["actual_total_timesteps"], 4096)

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

    def test_masked_study_fresh_pools_and_manifest(self):
        options = dict(include_maskable_ppo=True, evaluation_set="mask_validation")
        plan = study_plan("preview", **options)
        test = study_plan("research", include_maskable_ppo=True, evaluation_set="mask_test")
        self.assertEqual(plan["schema_version"], 2)
        self.assertEqual(plan["algorithms"], ["dqn", "ppo", "maskable_ppo"])
        self.assertEqual(plan["requested_total_timesteps"], 6144)
        self.assertEqual(test["requested_total_timesteps"], 122880)
        self.assertEqual(plan["action_catalog_size"], 27)
        self.assertEqual(plan["input"]["train_seeds"], test["input"]["train_seeds"])
        self.assertEqual({k: v for k, v in plan["input"].items() if k != "eval_seeds"},
                         {k: v for k, v in test["input"].items() if k != "eval_seeds"})
        old = set()
        for split in ("original", "catalog_validation", "catalog_test"):
            data = study_input(evaluation_set=split)
            old.update(data["train_seeds"])
            old.update(data["eval_seeds"])
        pools = [old, set(plan["input"]["train_seeds"]), set(plan["input"]["eval_seeds"]),
                 set(test["input"]["eval_seeds"])]
        for index, pool in enumerate(pools):
            for other in pools[index + 1:]:
                self.assertFalse(pool & other)
        for settings in ({"include_maskable_ppo": True},
                         {"evaluation_set": "mask_test"},
                         {**options, "action_variant": "affordable"}):
            with self.assertRaises(ValueError):
                study_plan("preview", **settings)
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "mask"
            def stub(data, directory, *, agent_seeds, timesteps, include_maskable_ppo):
                self.assertTrue(include_maskable_ppo)
                self.assertEqual(data, plan["input"])
                directory.mkdir()
                summary = {"algorithms": {name: {"runs": [{"actual_timesteps": timesteps}
                                                           for _ in agent_seeds]}
                                          for name in plan["algorithms"]}}
                (directory / "summary.json").write_text(json.dumps(summary))
                return summary
            with patch("src.budget_rl_study.benchmark", side_effect=stub):
                manifest = run_study("preview", output, **options)
            self.assertEqual(manifest["actual_total_timesteps"], 6144)
            self.assertEqual(json.loads((output / "manifest.json").read_text()), manifest)
            summary = json.loads((output / manifest["summary"]).read_text())
            self.assertEqual(set(summary["algorithms"]), set(plan["algorithms"]))
            self.assertEqual(sum(run["actual_timesteps"] for algorithm in summary["algorithms"].values()
                                 for run in algorithm["runs"]), manifest["actual_total_timesteps"])

    def test_allocation_study_reserved_pools_and_manifest(self):
        options = dict(allocation_study=True, evaluation_set="allocation_validation")
        plan = study_plan("research", **options)
        test = study_plan("research", allocation_study=True, evaluation_set="allocation_test")
        self.assertEqual(plan["schema_version"], 3)
        self.assertEqual(plan["comparison"], "balanced_coverage_v1")
        self.assertEqual(plan["algorithms"], ["ppo"])
        self.assertEqual(plan["requested_total_timesteps"], 40960)
        self.assertEqual(plan["action_catalog_size"], 27)
        self.assertEqual(plan["input"]["train_seeds"], list(range(4200000, 4200032)))
        self.assertEqual(plan["input"]["eval_seeds"], list(range(4300000, 4300040)))
        self.assertEqual(test["input"]["eval_seeds"], list(range(4400000, 4400040)))
        self.assertEqual({k: v for k, v in plan["input"].items() if k != "eval_seeds"},
                         {k: v for k, v in test["input"].items() if k != "eval_seeds"})
        old = set()
        for split in ("original", "catalog_validation", "catalog_test", "mask_validation", "mask_test"):
            data = study_input(evaluation_set=split, include_maskable_ppo=split.startswith("mask_"))
            old.update(data["train_seeds"])
            old.update(data["eval_seeds"])
        pools = [old, set(plan["input"]["train_seeds"]), set(plan["input"]["eval_seeds"]),
                 set(test["input"]["eval_seeds"])]
        for index, pool in enumerate(pools):
            for other in pools[index+1:]:
                self.assertFalse(pool & other)
        for invalid in ({**options, "include_maskable_ppo": True},
                        {**options, "action_variant": "affordable"},
                        {"allocation_study": True}, {"evaluation_set": "allocation_test"}):
            with self.assertRaises(ValueError):
                study_plan("research", **invalid)
        with self.assertRaisesRegex(ValueError, "research profile"):
            study_plan("preview", allocation_study=True, evaluation_set="allocation_test")
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "allocation"
            def stub(data, directory, *, agent_seeds, timesteps):
                self.assertEqual(data, plan["input"])
                self.assertEqual(agent_seeds, (42, 43, 44, 45, 46))
                directory.mkdir()
                summary = {"algorithms": {"ppo": {"runs": [
                    {"actual_timesteps": timesteps} for _ in agent_seeds]}}}
                (directory / "summary.json").write_text(json.dumps(summary))
                return summary
            with patch("src.budget_rl_study.allocation_benchmark", side_effect=stub):
                manifest = run_study("research", output, **options)
            self.assertEqual(manifest["actual_total_timesteps"], 40960)
            self.assertEqual(json.loads((output / "manifest.json").read_text()), manifest)
            self.assertTrue((output / manifest["summary"]).is_file())
