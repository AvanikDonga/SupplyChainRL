import csv
import io
import tempfile
import unittest
from pathlib import Path

from src.order_data import FIELDS, evaluate_at, features_at, load_orders, read_orders, timestamp
from src.order_demo import generate_csv


def dt(day):
    return timestamp(f"2025-01-{day:02d}T00:00:00Z")


def row(order, placed, observed, received=5, supplier="S", sku="X", ordered=5):
    return (order, supplier, sku, dt(placed).isoformat(), dt(observed).isoformat(),
            str(ordered), str(received))


def parse(*rows):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(FIELDS)
    writer.writerows(rows)
    stream.seek(0)
    return read_orders(stream)


class OrderPipelineTests(unittest.TestCase):
    def test_binary_fill_and_sorting(self):
        values = parse(row("b", 2, 4, 2), row("a", 1, 3, 6))
        self.assertEqual([o.order_id for o in values], ["a", "b"])
        self.assertEqual([o.filled for o in values], [1, 0])

    def test_late_and_boundary_outcomes_excluded(self):
        orders = parse(row("known", 1, 2), row("pending", 1, 8, 0),
                       row("boundary", 2, 5, 0), row("future", 5, 6, 0))
        feat = features_at(orders, dt(5))[("S", "X")]
        self.assertEqual(feat.observed_orders, 1)
        self.assertEqual(feat.historical_fill_rate, 1.0)

    def test_prediction_invariant_to_unobserved_outcomes(self):
        known = row("known", 1, 2)
        for received in (0, 5):
            orders = parse(known, row("unavailable", 2, 8, received),
                           row("test", 5, 6, 0))
            score = evaluate_at(orders, dt(5), dt(7), dt(9), 1)
            self.assertEqual(score["macro_brier_score"], 1.0)

    def test_pending_and_cold_start_coverage(self):
        orders = parse(row("known", 1, 2), row("test", 5, 6, 0),
                       row("pending", 6, 10), row("cold", 5, 6, supplier="NEW"))
        score = evaluate_at(orders, dt(5), dt(7), dt(8), 1)
        self.assertEqual((score["test_orders"], score["scored_orders"],
                          score["pending_outcomes"], score["cold_start_orders"]), (3, 1, 1, 1))
        self.assertAlmostEqual(score["coverage"], 1/3)
        self.assertEqual(score["macro_fill_rate_mae"], 1.0)

    def test_empty_metrics_are_null(self):
        scores = evaluate_at([], dt(5), dt(7), dt(8), 1)
        self.assertIsNone(scores["macro_brier_score"])
        self.assertIsNone(scores["coverage"])

    def test_schema_validation(self):
        for bad in [row("x", 3, 2), row("x", 1, 2, ordered=0),
                    row("x", 1, 2, received="NaN"), row("x", 1, 2, received=-1)]:
            with self.assertRaisesRegex(ValueError, "CSV row 2"):
                parse(bad)
        with self.assertRaisesRegex(ValueError, "duplicate order_id"):
            parse(row("x", 1, 2), row("x", 2, 3))
        with self.assertRaises(ValueError):
            read_orders(io.StringIO("order_id\na\n"))

    def test_timestamp_validation(self):
        with self.assertRaises(ValueError):
            timestamp("2025-01-01T00:00:00")
        self.assertEqual(timestamp("2025-01-01T01:00:00+01:00"), dt(1))

    def test_invalid_evaluation_window(self):
        for cutoff, end, asof in [(dt(5), dt(5), dt(8)), (dt(5), dt(8), dt(7))]:
            with self.assertRaises(ValueError):
                evaluate_at([], cutoff, end, asof)

    def test_synthetic_csv_reproducibility(self):
        with tempfile.TemporaryDirectory() as directory:
            a, b = Path(directory)/"a.csv", Path(directory)/"b.csv"
            generate_csv(a, 42, 3, 10)
            generate_csv(b, 42, 3, 10)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            self.assertEqual(len(load_orders(a)), 30)


if __name__ == "__main__":
    unittest.main()
