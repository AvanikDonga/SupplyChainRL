import unittest

from src.inventory import Config
from src.policy_eval import baseline_policies, compare, evaluate_policy, no_order, order_up_to


class PolicyEvaluationTests(unittest.TestCase):
    def test_matched_demand_and_repeatability(self):
        config = Config()
        policies = baseline_policies(config)
        first = compare(config, policies, range(20, 25))
        self.assertEqual(first, compare(config, policies, range(20, 25)))
        self.assertEqual([e["demand"] for e in first["no_order"]["episodes"]],
                         [e["demand"] for e in first["order_up_to"]["episodes"]])
        for result in first.values():
            for e in result["episodes"]:
                self.assertEqual(e["served"] + e["lost"], e["demand"])

    def test_no_demand_has_undefined_fill_rate(self):
        result = evaluate_policy(Config(max_demand=0), no_order, [4])
        self.assertIsNone(result["unit_fill_rate"])
        self.assertIsNone(result["cost_sample_std_cents"])

    def test_order_up_to_respects_pipeline_and_action_bound(self):
        policy = order_up_to(Config(max_order=5), 10)
        self.assertEqual(policy((0, 0, 0, 0, 0)), 5)
        self.assertEqual(policy((0, 5, 0, 2, 2)), 1)
        self.assertEqual(policy((0, 9, 0, 2, 2)), 0)

    def test_reject_empty_and_duplicate_seeds(self):
        for seeds in ([], [1, 1]):
            with self.assertRaises(ValueError):
                evaluate_policy(Config(), no_order, seeds)

    def test_invalid_action_propagates(self):
        with self.assertRaises(ValueError):
            evaluate_policy(Config(), lambda _: -1, [3])


if __name__ == "__main__":
    unittest.main()
