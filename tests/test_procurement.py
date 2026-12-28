from contextlib import redirect_stderr
import io
import itertools
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from src.procurement import Supplier, demo, from_json, main, optimize_procurement

FIXTURE = Path(__file__).resolve().parents[1] / "examples/procurement.json"


class ProcurementTests(unittest.TestCase):
    def test_fixture_and_cli(self):
        result = demo()
        self.assertEqual(result, from_json(json.loads(FIXTURE.read_text())))
        self.assertEqual(result["ordered_units"], 100)
        self.assertEqual(result["unmet_units"], 0)
        self.assertEqual(result["purchase_cost_cents"], 800)
        self.assertEqual(result["no_purchase_penalty_cents"], 2000)
        self.assertEqual([s["ordered_units"] for s in result["suppliers"]], [60, 0, 40])
        output = subprocess.check_output([sys.executable, "-m", "src.procurement",
                                          "--input", str(FIXTURE)], text=True)
        self.assertEqual(json.loads(output), result)

    def test_cli_rejects_duplicate_json_keys(self):
        valid = FIXTURE.read_text()
        duplicates = (
            valid.replace('"required_units": 100', '"required_units": 100, "required_units": 0'),
            valid.replace('"supplier_id": "North"', '"supplier_id": "North", "supplier_id": "Other"'),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scenario.json"
            for text in duplicates:
                with self.subTest(text=text):
                    path.write_text(text)
                    result = subprocess.run([sys.executable, "-m", "src.procurement",
                                             "--input", str(path)], text=True, capture_output=True)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("duplicate JSON object key", result.stderr)
                    self.assertEqual(result.stdout, "")

    def test_cli_reports_specific_input_errors(self):
        config = json.loads(FIXTURE.read_text())
        config["suppliers"] = [config["suppliers"][0]] * 2
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scenario.json"
            command = [sys.executable, "-m", "src.procurement", "--input", str(path)]
            missing = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(missing.returncode, 2)
            self.assertIn("unable to read procurement input:", missing.stderr)
            for data, message in (
                (json.dumps(config), "supplier IDs must be unique"),
                ("{", "Expecting property name"),
            ):
                with self.subTest(message=message):
                    path.write_text(data)
                    result = subprocess.run(command, text=True, capture_output=True)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(message, result.stderr)
                    self.assertEqual(result.stdout, "")

    def test_cli_recursion_error_has_specific_message(self):
        # Decoder recursion limits differ across Python versions.
        stderr = io.StringIO()
        with patch.object(sys, "argv", ["procurement", "--input", str(FIXTURE)]), \
                patch("src.procurement.json.loads", side_effect=RecursionError), redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as exc:
                main()
        self.assertEqual(exc.exception.code, 2)
        self.assertIn("procurement JSON nesting is too deep", stderr.getvalue())

    def test_fixed_fee_beats_cheapest_unit_greedy(self):
        result = optimize_procurement("X", 5, 2, 100,
                                     [Supplier("A", 5, 1, 50, 2), Supplier("B", 5, 4, 0, 2)])
        self.assertEqual(result["purchase_cost_cents"], 20)
        self.assertEqual([s["ordered_units"] for s in result["suppliers"]], [0, 5])

    def test_shortage_and_deadline(self):
        result = optimize_procurement("X", 8, 2, 4,
                                     [Supplier("A", 3, 1, 0, 2), Supplier("B", 5, 0, 0, 3),
                                      Supplier("C", 8, 5, 0, 1)])
        self.assertEqual(result["ordered_units"], 3)
        self.assertEqual(result["unmet_units"], 5)
        self.assertEqual(result["optimized_cost_cents"], 23)
        self.assertEqual(result["on_time_capacity_units"], 11)
        self.assertFalse(result["suppliers"][1]["eligible_by_deadline"])

    def test_ties_and_zero_demand(self):
        suppliers = [Supplier("B", 5, 2, 0, 0), Supplier("A", 5, 2, 0, 0)]
        report = optimize_procurement("X", 5, 0, 2, suppliers)
        self.assertEqual([s["ordered_units"] for s in report["suppliers"]], [5, 0])
        self.assertEqual(report, optimize_procurement("X", 5, 0, 2, suppliers[::-1]))
        zero = optimize_procurement("X", 0, 0, 5, suppliers)
        self.assertEqual(zero["optimized_cost_cents"], 0)
        self.assertEqual(zero["ordered_units"], 0)

    def test_no_supplier_on_time(self):
        report = optimize_procurement("X", 4, 0, 7, [Supplier("A", 9, 0, 0, 1)])
        self.assertEqual(report["unmet_units"], 4)
        self.assertEqual(report["optimized_cost_cents"], 28)

    def test_exactness_against_exhaustive_enumeration(self):
        rng = random.Random(931)
        for _ in range(150):
            demand, deadline, penalty = rng.randrange(8), rng.randrange(4), rng.randrange(10)
            suppliers = [Supplier(str(i), rng.randrange(5), rng.randrange(10),
                                  rng.randrange(12), rng.randrange(4)) for i in range(3)]
            candidates = []
            for quantities in itertools.product(*(range(s.capacity + 1) if s.lead_time_days <= deadline
                                                  else range(1) for s in suppliers)):
                total = sum(quantities)
                if total > demand:
                    continue
                cost = sum(q * s.unit_cost_cents + (s.fixed_order_cost_cents if q else 0)
                           for q, s in zip(quantities, suppliers))
                candidates.append((cost + (demand - total)*penalty, demand-total))
            report = optimize_procurement("X", demand, deadline, penalty, suppliers)
            self.assertEqual((report["optimized_cost_cents"], report["unmet_units"]), min(candidates))
            self.assertEqual(report["ordered_units"] + report["unmet_units"], demand)
            self.assertEqual(report["purchase_cost_cents"] + report["shortage_penalty_cents"],
                             report["optimized_cost_cents"])
            self.assertEqual(sum(s["ordered_units"] for s in report["suppliers"]), report["ordered_units"])
            self.assertEqual(sum(s["purchase_cost_cents"] for s in report["suppliers"]),
                             report["purchase_cost_cents"])
            for row in report["suppliers"]:
                self.assertLessEqual(row["ordered_units"], row["capacity"])
                if not row["eligible_by_deadline"]:
                    self.assertEqual(row["ordered_units"], 0)

    def test_invalid_values_and_bound(self):
        valid = Supplier("A", 2, 1, 0, 0)
        for args in [("X", True, 2, 4, [valid]), ("=X", 2, 2, 4, [valid]),
                     ("X", 2, 366, 4, [valid]), ("X", 2, 2, -1, [valid]),
                     ("X", 2, 2, 4, [valid, valid]), ("X", 2, 2, 4, []),
                     ("X", 2, 2, 4, [{}]),
                     ("X", 2000, 2, 4, [Supplier(str(i),2000,1,0,0) for i in range(12)])]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                optimize_procurement(*args)
        for values in [("A", -1, 0, 0, 1), ("A", 1, 0, True, 1), ("A", 1, 0, 0, -1)]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                Supplier(*values)
        for data in [{}, {"sku_id": "X"}, {**json.loads(FIXTURE.read_text()), "suppliers": [{}]}]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                from_json(data)
