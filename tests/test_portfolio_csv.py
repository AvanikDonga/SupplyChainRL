import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from src.portfolio_csv import MAX_CSV_BYTES, optimize_csv, parse_csv, summary_csv
from src.portfolio_optimization import demo, from_json

HEADER = "sku_id,targets,service_target,space_per_unit,max_demand,supplier_fill_prob"
SAMPLE = HEADER + '\r\n"B","10;20;30",0.1,2,10,0.7\r\n-A,10;20;30,0.1,1,,\r\n'


class PortfolioCSVTests(unittest.TestCase):
    def test_bundled_sample_matches_builtin_demo(self):
        sample = Path(__file__).resolve().parents[1] / "examples" / "portfolio.csv"
        self.assertEqual(optimize_csv(sample.read_text(encoding="utf-8"),
                                      capacity=75, episodes=40), demo())

    def test_csv_json_parity_and_order(self):
        expected = from_json({"capacity": 90, "episodes": 5, "skus": [
            {"sku_id": "-A", "targets": [10, 20, 30], "service_target": 0.1, "space_per_unit": 1},
            {"sku_id": "B", "targets": [10, 20, 30], "service_target": 0.1, "space_per_unit": 2,
             "config": {"max_demand": 10, "supplier_fill_prob": 0.7}},
        ]})
        result = optimize_csv("\ufeff" + SAMPLE, capacity=90, episodes=5)
        self.assertEqual(result, expected)
        self.assertEqual(result["status"], "feasible")

    def test_summary_matches_report_and_spreadsheet_escapes_id(self):
        report = optimize_csv(SAMPLE, capacity=90, episodes=5)
        rows = list(csv.DictReader(io.StringIO(summary_csv(report))))
        self.assertEqual([row["sku_id"] for row in rows], ["'-A", "B"])
        for row, item in zip(rows, report["allocation"]["items"]):
            self.assertEqual(int(row["selected_target_units"]), item["selected_tuning"]["target_units"])
            self.assertEqual(int(row["sku_capacity_used"]), item["selected_tuning"]["planning_capacity"])
            self.assertEqual(float(row["held_out_mean_cost_cents"]), item["held_out"]["metrics"]["mean_cost_cents"])
            self.assertEqual(float(row["held_out_aggregate_fill_rate"]), item["held_out"]["metrics"]["aggregate_fill_rate"])
            self.assertEqual(int(row["capacity_used"]), report["allocation"]["planning_capacity_used"])

    def test_infeasible_summary_has_blank_not_zero(self):
        result = optimize_csv(SAMPLE, capacity=0, episodes=5)
        rows = list(csv.DictReader(io.StringIO(summary_csv(result))))
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row["status"], "infeasible")
            for column in ("selected_target_units", "sku_capacity_used", "capacity_used",
                           "held_out_mean_cost_cents", "held_out_aggregate_fill_rate",
                           "held_out_service_target_met"):
                self.assertEqual(row[column], "")

    def test_rejects_malformed_csv_and_bad_values(self):
        invalid = [
            "", "sku_id,targets,targets\nA,1,2", "sku_id,unknown\nA,1",
            "sku_id,targets,path\nA,1,private", "sku_id,targets\nA,1,2",
            'sku_id,targets\n"A,1', "sku_id,targets\nA,1;",
            "sku_id,targets\nA,1e2", "sku_id,targets\nA,-1",
            "sku_id,targets,service_target\nA,1,NaN",
            "sku_id,targets,supplier_fill_prob\nA,1,1.1",
            "sku_id,targets\n" + "\n".join(f"A{i},1" for i in range(21)),
            "sku_id,targets\nA," + ";".join(map(str, range(501))),
            "x" * (MAX_CSV_BYTES + 1),
        ]
        for text in invalid:
            with self.subTest(text=text[:80]), self.assertRaises(ValueError):
                parse_csv(text)
        for text in ("sku_id,targets\nA,1;1", "sku_id,targets\nA,1\nA,2",
                     "sku_id,targets\n=evil,1", "sku_id,targets,horizon\nA,1,0"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                optimize_csv(text, capacity=90, episodes=5)

    def test_cli_formats_and_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.csv"
            path.write_bytes(SAMPLE.encode("utf-8"))
            command = [sys.executable, "-m", "src.portfolio_csv", "--input", str(path),
                       "--capacity", "90", "--episodes", "5"]
            result = subprocess.run(command, capture_output=True, check=True)
            report = json.loads(result.stdout)
            result = subprocess.run(command + ["--format", "csv"], capture_output=True, check=True)
            self.assertEqual(result.stdout.decode("utf-8"), summary_csv(report))
            path.write_bytes(b"sku_id,targets\nA,\xff")
            result = subprocess.run(command, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn(b"unable to read UTF-8 CSV input", result.stderr)
            self.assertEqual(result.stdout, b"")


if __name__ == "__main__":
    unittest.main()
