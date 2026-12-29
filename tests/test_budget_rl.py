from dataclasses import replace
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.budget_rl import action_catalog, affordable_action_catalog, canonical_action_mask, project_action, train_and_evaluate
from src.multi_sku_inventory import MultiSKUInventory, skus_from_json

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/budget-rl-training.json"
GYM = (os.getenv("REQUIRE_INTEGRATIONS") == "1" or os.getenv("REQUIRE_TRAINING") == "1"
       or importlib.util.find_spec("gymnasium") is not None)
TRAINING = (os.getenv("REQUIRE_TRAINING") == "1"
            or importlib.util.find_spec("stable_baselines3") is not None)

MASKED_TRAINING = (os.getenv("REQUIRE_MASKED_TRAINING") == "1"
                   or importlib.util.find_spec("sb3_contrib") is not None)


class BudgetRLTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(EXAMPLE.read_text())
        self.skus = skus_from_json(self.data["skus"])
        self.budgets = {"daily_budget_cents": 20, "episode_budget_cents": 41}
        self.catalog = action_catalog(self.skus, self.data["actions"])

    def test_action_catalog(self):
        self.assertEqual(self.catalog, action_catalog(self.skus[::-1], self.data["actions"]))
        for actions in ([{"A": 1, "B": 1}], [{"A": 0, "B": 0}] * 2,
                        [{"A": 0, "B": 0}, {"A": 7, "B": 0}],
                        [{"A": False, "B": 0}]):
            with self.subTest(actions=actions), self.assertRaises(ValueError):
                action_catalog(self.skus, actions)

    def test_affordable_catalog_uses_both_caps_and_fixed_fees(self):
        requests = self.data["actions"]
        self.assertEqual(affordable_action_catalog(self.skus, requests, **self.budgets),
                         ((0, 0), (0, 2), (2, 0), (2, 2), (4, 0), (6, 0)))
        self.assertEqual(affordable_action_catalog(self.skus[::-1], requests,
                                                  daily_budget_cents=20, episode_budget_cents=8),
                         ((0, 0), (2, 0)))
        free_a = replace(self.skus[0], config=replace(self.skus[0].config, fixed_order=0, unit_order=0))
        self.assertEqual(affordable_action_catalog((free_a, self.skus[1]), requests,
                                                  daily_budget_cents=0, episode_budget_cents=0),
                         ((0, 0), (2, 0), (4, 0), (6, 0)))
        for bad in (-1, True):
            with self.assertRaises(ValueError):
                affordable_action_catalog(self.skus, requests,
                                          daily_budget_cents=bad, episode_budget_cents=41)
        with self.assertRaises(ValueError):
            affordable_action_catalog(self.skus, [{"A": 1, "B": 1}], **self.budgets)

    def test_projection_and_exact_budget(self):
        core = MultiSKUInventory(self.skus, **self.budgets, seed=1)
        for day in range(4):
            orders = project_action(self.skus, core.observation(), (6, 4))
            if day == 0:
                self.assertEqual(orders, {"A": 6, "B": 0})
            row = core.step(orders)
            self.assertLessEqual(row.purchase_spend_cents, 20)
            self.assertGreaterEqual(row.remaining_episode_budget_cents, 0)
        self.assertTrue(core.done)
        self.assertEqual(core.observation().remaining_episode_budget_cents, 1)

    def test_canonical_mask_preserves_all_projected_orders(self):
        # Fresh synthetic diagnostic trajectories; no evaluated model or test pool.
        for seed in (3100000, 3100001, 3100002):
            core = MultiSKUInventory(self.skus, **self.budgets, seed=seed)
            for _ in range(4):
                state = core.observation()
                mask = canonical_action_mask(self.skus, state, self.catalog)
                executed = [tuple(project_action(self.skus, state, row).values())
                            for row in self.catalog]
                selected = [row for row, keep in zip(executed, mask) if keep]
                self.assertEqual(len(selected), len(set(executed)))
                self.assertEqual(set(selected), set(executed))
                self.assertTrue(mask[self.catalog.index((0, 0))])
                self.assertEqual(mask, canonical_action_mask(self.skus[::-1], state, self.catalog))
                self.assertEqual(core.observation(), state)
                for index, row in enumerate(self.catalog):
                    if row == executed[index]:
                        self.assertTrue(mask[index])
                # The existing simulator validates every chosen action.
                chosen = max(selected, key=sum)
                result = core.step(dict(zip(("A", "B"), chosen)))
                self.assertLessEqual(result.purchase_spend_cents, self.budgets["daily_budget_cents"])
                self.assertGreaterEqual(result.remaining_episode_budget_cents, 0)

    def test_canonical_mask_prefers_exact_and_preserves_zero_fallback(self):
        core = MultiSKUInventory(self.skus, **self.budgets, seed=1)
        # (6,4) and (6,0) project to the same vector; prefer the later exact request.
        catalog = ((6, 4), (6, 0), (0, 0))
        self.assertEqual(canonical_action_mask(self.skus, core.observation(), catalog),
                         (False, True, True))
        # No exact representative: retain the first catalog index.
        self.assertEqual(canonical_action_mask(self.skus, core.observation(),
                                               ((6, 4), (6, 2), (0, 0))),
                         (True, False, True))
        empty = MultiSKUInventory(self.skus, daily_budget_cents=0, episode_budget_cents=0, seed=1)
        self.assertEqual(canonical_action_mask(self.skus, empty.observation(), catalog),
                         (False, False, True))
        free_a = replace(self.skus[0], config=replace(self.skus[0].config,
                                                        fixed_order=0, unit_order=0))
        free_skus = (free_a, self.skus[1])
        free_core = MultiSKUInventory(free_skus, daily_budget_cents=0,
                                      episode_budget_cents=0, seed=1)
        self.assertEqual(canonical_action_mask(free_skus, free_core.observation(),
                                               ((6, 4), (6, 0), (0, 0))),
                         (False, True, True))
        for invalid in (((0, 0), (0, 0)), ((6, 0),), ((0, 0), (1,)),
                        ((0, 0), (True, 0))):
            with self.subTest(catalog=invalid), self.assertRaises(ValueError):
                canonical_action_mask(self.skus, core.observation(), invalid)

    def test_disjoint_seeds_required_before_import_or_write(self):
        self.data["eval_seeds"] = self.data["train_seeds"]
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "run"
            with self.assertRaisesRegex(ValueError, "disjoint"):
                train_and_evaluate(self.data, output)
            self.assertFalse(output.exists())

    @unittest.skipUnless(GYM, "Gymnasium optional")
    def test_gym_parity(self):
        from gymnasium.utils.env_checker import check_env
        from src.gym_budget_inventory import BudgetInventoryEnv
        env = BudgetInventoryEnv(self.skus, self.catalog, **self.budgets, scenario_seeds=(8,))
        try:
            check_env(env, skip_render_check=True)
            obs, _ = env.reset(seed=5)
            self.assertTrue(env.observation_space.contains(obs))
            core = MultiSKUInventory(self.skus, **self.budgets, seed=8)
            for day in range(4):
                mask = env.action_masks()
                self.assertEqual(mask.tolist(), list(canonical_action_mask(
                    self.skus, core.observation(), self.catalog)))
                self.assertTrue(mask[self.catalog.index((0, 0))])
                expected_orders = project_action(self.skus, core.observation(), self.catalog[-1])
                expected = core.step(expected_orders)
                obs, reward, terminated, truncated, info = env.step(len(self.catalog) - 1)
                self.assertEqual(info["day"], expected)
                self.assertEqual(info["orders"], expected_orders)
                self.assertEqual(reward, -sum(row.total_cost_cents for _, row in expected.items) / 100)
                self.assertEqual(terminated, day == 3)
                self.assertFalse(truncated)
                self.assertTrue(env.observation_space.contains(obs))
                self.assertTrue(info["projected"])
            with self.assertRaisesRegex(RuntimeError, "reset"):
                env.action_masks()
        finally:
            env.close()

    @unittest.skipUnless(TRAINING, "SB3 optional")
    def test_checkpoint_training_and_matched_evaluation(self):
        self.data["train_seeds"] = [7, 8]
        self.data["eval_seeds"] = [90, 91]
        with tempfile.TemporaryDirectory() as root:
            for algorithm in ("dqn", "ppo"):
                with self.subTest(algorithm=algorithm):
                    output = Path(root) / algorithm
                    report = train_and_evaluate(self.data, output, algorithm=algorithm, timesteps=128)
                    self.assertTrue((output / "model.zip").is_file())
                    self.assertEqual(json.loads((output / "results.json").read_text()), report)
                    self.assertGreaterEqual(report["actual_timesteps"], 128)
                    self.assertNotIn("action_masking", report)
                    self.assertTrue(all("available_action_counts" not in row
                                        for row in report["evaluation"][algorithm]["episodes"]))
                    policies = report["evaluation"]
                    self.assertEqual(set(policies), {"no_order", "order_up_to", "shortage_priority", algorithm})
                    for policy in policies.values():
                        self.assertEqual([row["seed"] for row in policy["episodes"]], [90, 91])
                        self.assertEqual(policy["total_demand"], policies["no_order"]["total_demand"])
                        for row in policy["episodes"]:
                            self.assertLessEqual(row["purchase_spend_cents"], 41)
                            self.assertEqual(row["purchase_spend_cents"] + row["remaining_episode_budget_cents"], 41)
                            self.assertEqual(set(row["per_sku"]), {"A", "B"})

    @unittest.skipUnless(MASKED_TRAINING, "SB3 Contrib optional")
    def test_maskable_ppo_training_and_checkpoint_evaluation(self):
        from sb3_contrib import MaskablePPO
        from src.gym_budget_inventory import BudgetInventoryEnv

        self.data["train_seeds"] = [3100100, 3100101]
        self.data["eval_seeds"] = [3100200, 3100201]
        # Check every actual simulator decision, including the training rollout.
        original_step = BudgetInventoryEnv.step
        original_predict = MaskablePPO.predict
        step_masks = []
        prediction_masks = []

        def checked_step(env, action):
            mask = env.action_masks()
            self.assertTrue(mask[int(action)])
            step_masks.append(mask.tolist())
            return original_step(env, action)

        def checked_predict(model, observation, *args, **kwargs):
            mask = kwargs.get("action_masks")
            self.assertIsNotNone(mask)
            prediction_masks.append(mask.tolist())
            return original_predict(model, observation, *args, **kwargs)

        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "masked"
            with patch.object(BudgetInventoryEnv, "step", checked_step), \
                    patch.object(MaskablePPO, "predict", checked_predict):
                report = train_and_evaluate(self.data, output,
                                            algorithm="maskable_ppo", timesteps=128)
            self.assertTrue((output / "model.zip").is_file())
            self.assertEqual(json.loads((output / "results.json").read_text()), report)
            self.assertEqual(report["action_masking"], "canonical_projected_orders_v1")
            policies = report["evaluation"]
            self.assertEqual(set(policies), {"no_order", "order_up_to",
                                             "shortage_priority", "maskable_ppo"})
            for policy in policies.values():
                self.assertEqual([row["seed"] for row in policy["episodes"]], [3100200, 3100201])
                self.assertEqual(policy["total_demand"], policies["no_order"]["total_demand"])
            counts = []
            for row in policies["maskable_ppo"]["episodes"]:
                self.assertEqual(row["purchase_spend_cents"] + row["remaining_episode_budget_cents"],
                                 self.data["episode_budget_cents"])
                self.assertEqual(set(row["per_sku"]), {"A", "B"})
                self.assertEqual(len(row["available_action_counts"]), 4)
                counts.extend(row["available_action_counts"])
            self.assertEqual(len(step_masks), report["actual_timesteps"] + len(counts))
            self.assertEqual(prediction_masks, step_masks[-len(counts):])
            self.assertEqual(counts, [sum(mask) for mask in prediction_masks])
            self.assertTrue(all(1 <= count <= len(self.catalog) for count in counts))
            self.assertTrue(any(count < len(self.catalog) for count in counts))
            self.assertTrue(any(not all(mask) for mask in step_masks[:report["actual_timesteps"]]))
