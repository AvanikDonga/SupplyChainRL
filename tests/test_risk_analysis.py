import unittest

from src.risk_analysis import nearest_rank, paired_cost_delta, run_stress_test, summarize_risk


class RiskAnalysisTests(unittest.TestCase):
    def test_tail_and_service_metrics(self):
        episodes = [dict(seed=i, cost_cents=i + 1, demand=10, served=9, lost=1)
                    for i in range(20)]
        episodes.append(dict(seed=20, cost_cents=100, demand=0, served=0, lost=0))
        result = summarize_risk(episodes, 0.9)
        self.assertEqual(result["p95_cost_cents"], 20)
        self.assertEqual(result["worst_5pct_mean_cost_cents"], 60)
        self.assertEqual(result["tail_episode_count"], 2)
        self.assertEqual(result["service_failure_probability"], 0)
        self.assertEqual(result["service_eligible_episodes"], 20)
        self.assertEqual(result["aggregate_fill_rate"], 0.9)

    def test_no_demand_returns_null_service(self):
        result = summarize_risk([dict(cost_cents=0, demand=0, served=0, lost=0)], 0.95)
        self.assertIsNone(result["aggregate_fill_rate"])
        self.assertIsNone(result["service_failure_probability"])

    def test_paired_constant_difference_and_reversed_input(self):
        ref = [dict(seed=i, cost_cents=i + 10) for i in range(4)]
        candidate = [dict(seed=i, cost_cents=i + 7) for i in reversed(range(4))]
        result = paired_cost_delta(ref, candidate, bootstrap_samples=20, seed=7)
        self.assertEqual(result["mean_candidate_minus_reference_cents"], -3)
        self.assertEqual(result["bootstrap_95pct_interval_cents"], [-3, -3])
        self.assertEqual(result["candidate_cheaper_fraction"], 1)

    def test_invalid_pairs_and_quantile(self):
        with self.assertRaises(ValueError):
            paired_cost_delta([dict(seed=1, cost_cents=1)],
                              [dict(seed=2, cost_cents=1)],
                              bootstrap_samples=10, seed=1)
        with self.assertRaises(ValueError):
            nearest_rank([], 0.95)
        with self.assertRaises(ValueError):
            run_stress_test(episodes=1)

    def test_reproducible_stress_report(self):
        kwargs = dict(episodes=10, seed=123, bootstrap_samples=20)
        first = run_stress_test(**kwargs)
        self.assertEqual(first, run_stress_test(**kwargs))
        self.assertEqual(len(first["scenarios"]), 4)
        self.assertEqual(first["policy_targets_units"],
                         {"nominal_target": 16, "buffered_target": 24})
        for scenario in first["scenarios"].values():
            self.assertEqual(scenario["buffered_vs_nominal"]["matched_episodes"], 10)
            for result in scenario["policies"].values():
                self.assertTrue(0 <= result["aggregate_fill_rate"] <= 1)
                self.assertTrue(0 <= result["service_failure_probability"] <= 1)


if __name__ == "__main__":
    unittest.main()
