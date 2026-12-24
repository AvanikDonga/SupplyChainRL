from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from src.demand_history import parse_history, summarize_history

HEADER = "date,warehouse_id,sku_id,demand_units\n"
FIXTURE = Path(__file__).resolve().parents[1] / "examples/demand-history.csv"


class DemandHistoryTests(unittest.TestCase):
    def test_sorted_pairs_and_days(self):
        data = HEADER + "2024-03-01,B,X,8\n2024-03-01,A,X,5\n2024-02-29,A,X,0\n"
        result = parse_history(data)
        self.assertEqual([(s.warehouse_id, s.sku_id) for s in result], [("A", "X"), ("B", "X")])
        self.assertEqual(result[0].start_date, date(2024, 2, 29))
        self.assertEqual(result[0].daily_units, (0, 5))
        self.assertEqual(result[1].daily_units, (8,))

    def test_fixture_summary(self):
        report = summarize_history(FIXTURE.read_text())
        self.assertEqual(report["series_count"], 2)
        self.assertEqual(report["observation_count"], 8)
        north, south = report["series"]
        self.assertEqual(north, {"warehouse_id": "North", "sku_id": "Widget-A",
                                "first_date": "2026-01-01", "last_date": "2026-01-04",
                                "observations": 4, "total_demand_units": 40,
                                "mean_daily_units": 10.0, "zero_demand_days": 1,
                                "peak_daily_units": 18})
        self.assertEqual(south["total_demand_units"], 32)
        self.assertEqual(south["mean_daily_units"], 8.0)

    def test_gap_and_duplicate_rejected(self):
        first = "2026-01-01,A,X,0\n"
        for second, error in [("2026-01-03,A,X,4\n", "missing"), (first, "duplicate")]:
            with self.subTest(second=second), self.assertRaisesRegex(ValueError, error):
                parse_history(HEADER + first + second)

    def test_bad_fields_and_rows(self):
        for row in ["2025-02-29,A,X,1", "20260101,A,X,1", "2026-01-01,A,X,-1",
                    "2026-01-01,A,X,1.5", "2026-01-01,A,X,1000001",
                    "2026-01-01,A,=BAD,2", "2026-01-01,,X,2",
                    "2026-01-01,A,X", '2026-01-01,A,X,"1']:
            with self.subTest(row=row), self.assertRaises(ValueError):
                parse_history(HEADER + row + "\n")
        for header in ["date,warehouse_id,sku_id,sku_id", "date,warehouse_id,sku_id,demand_units,extra", HEADER]:
            with self.subTest(header=header), self.assertRaises(ValueError):
                parse_history(header)

    def test_bom_and_column_order(self):
        result = parse_history("\ufeffsku_id,demand_units,date,warehouse_id\r\nX,1000000,2026-01-01,A\r\n")
        self.assertEqual(result[0].daily_units, (1000000,))

    def test_resource_limits(self):
        data = HEADER + "2026-01-01,A,X,1\n2026-01-01,B,X,2\n"
        for name, limit in [("MAX_CSV_BYTES", 10), ("MAX_ROWS", 1), ("MAX_SERIES", 1)]:
            with self.subTest(name=name), patch("src.demand_history." + name, limit):
                with self.assertRaisesRegex(ValueError, "exceeds"):
                    parse_history(data)

    def test_cli_fixture(self):
        output = subprocess.check_output([sys.executable, "-m", "src.demand_history",
                                          "--input", str(FIXTURE)], text=True)
        self.assertEqual(json.loads(output), summarize_history(FIXTURE.read_text()))
