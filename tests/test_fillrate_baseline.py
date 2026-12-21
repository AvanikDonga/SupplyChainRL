import unittest

from src.fillrate_baseline import benchmark, evaluate_pair, synthetic_sequences


class FillRateBaselineTests(unittest.TestCase):
    def test_prediction_uses_only_history(self):
        low = evaluate_pair([1, 0, 1, 0, 0, 0], 2)
        high = evaluate_pair([1, 0, 1, 0, 1, 1], 2)
        self.assertEqual(low["predicted_fill_rate"], 0.5)
        self.assertEqual(high["predicted_fill_rate"], 0.5)
        self.assertEqual(low["observed_fill_rate"], 0.0)
        self.assertEqual(high["observed_fill_rate"], 1.0)

    def test_known_metrics(self):
        result = evaluate_pair([1, 1, 0, 0], 2)
        self.assertEqual(result["absolute_error"], 1.0)
        self.assertEqual(result["brier_score"], 1.0)

    def test_invalid_inputs(self):
        for seq, horizon in [([], 1), ([1], 1), ([1, 0], 0),
                             ([1, 0], -1), ([1, 2], 1), ([1, 0], 0.5)]:
            with self.subTest(seq=seq, horizon=horizon):
                with self.assertRaises(ValueError):
                    evaluate_pair(seq, horizon)

    def test_seeded_generation(self):
        a = synthetic_sequences(42, 3, 5)
        self.assertEqual(a, synthetic_sequences(42, 3, 5))
        self.assertEqual(len(a), 3)
        self.assertTrue(all(len(seq) == 5 and set(seq) <= {0, 1} for seq in a))

    def test_benchmark_deterministic_and_bounded(self):
        first = benchmark()
        self.assertEqual(first, benchmark())
        self.assertEqual(first["pairs"], 100)
        for key in ("macro_fill_rate_mae", "macro_brier_score"):
            self.assertGreaterEqual(first[key], 0.0)
            self.assertLessEqual(first[key], 1.0)

    def test_invalid_synthetic_dimensions(self):
        for pairs, orders in [(0, 5), (3, 1)]:
            with self.assertRaises(ValueError):
                synthetic_sequences(42, pairs, orders)


if __name__ == "__main__":
    unittest.main()
