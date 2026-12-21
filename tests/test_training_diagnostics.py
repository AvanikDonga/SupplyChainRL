import unittest

from src.inventory import Config
from src.policy_eval import evaluate_policy
from src.training_diagnostics import diagnose_policy, validation_seeds


class TrainingDiagnosticsTests(unittest.TestCase):
    def test_cost_components_and_undefined_fill(self):
        config = Config(horizon=2, initial_stock=2, max_demand=0, lead_time=1,
                        supplier_fill_prob=1)
        result = diagnose_policy(config, lambda _: 1, [1, 2])
        self.assertEqual(result["action_counts"], {"1": 4})
        self.assertEqual(result["mean_episode_cost_components_cents"],
                         {"holding": 25, "shortage": 0, "ordering": 64})
        self.assertEqual(result["mean_episode_cost_cents"], 89)
        self.assertIsNone(result["unit_fill_rate"])
        self.assertEqual(result["mean_end_period_stock_units"], 2.5)

    def test_diagnostics_match_existing_policy_evaluator(self):
        config = Config()
        for policy in (lambda _: 0, lambda _: config.max_order):
            with self.subTest(policy=policy):
                seeds = [100, 101, 102]
                result = diagnose_policy(config, policy, seeds)
                base = evaluate_policy(config, policy, seeds)
                self.assertEqual(result["mean_episode_cost_cents"], base["mean_cost_cents"])
                self.assertEqual(result["unit_fill_rate"], base["unit_fill_rate"])
                self.assertEqual(result["total_lost_units"], base["total_lost_units"])
                self.assertEqual(result, diagnose_policy(config, policy, seeds))
                self.assertEqual(result["zero_order_fraction"] + result["max_order_fraction"], 1)
                self.assertEqual(sum(result["action_counts"].values()), config.horizon * len(seeds))

    def test_disjoint_validation_seeds(self):
        settings = dict(train_seeds=[11, 22], eval_start=100, episodes=3,
                        validation_start=200, validation_episodes=2, diagnostic_interval=64)
        self.assertEqual(validation_seeds(**settings), [200, 201])
        self.assertEqual(validation_seeds(**(settings | {"diagnostic_interval": 0})), [])
        for change in ({"validation_start": 102}, {"validation_start": 22},
                       {"validation_episodes": 0}, {"diagnostic_interval": -1}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validation_seeds(**(settings | change))

    def test_duplicate_seed_rejected(self):
        with self.assertRaises(ValueError):
            diagnose_policy(Config(), lambda _: 0, [1, 1])
