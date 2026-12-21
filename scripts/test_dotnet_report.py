"""Cross-language integration check against actual Python Monte Carlo output."""
import csv
import io
import json
from pathlib import Path
import subprocess
import tempfile

from src.risk_analysis import run_stress_test

PROJECT = Path("dotnet/RiskReport/RiskReport.csproj")


def run(path, *args):
    return subprocess.run(
        ["dotnet", "run", "--project", str(PROJECT), "--configuration", "Release",
         "--no-build", "--", str(path), *args], capture_output=True, text=True, check=False,
    )


def main():
    data = run_stress_test(episodes=20, bootstrap_samples=50)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "risk.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        result = run(path)
        if result.returncode:
            raise RuntimeError(result.stderr)
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        assert len(rows) == 12
        assert len({(r["scenario"], r["policy"]) for r in rows}) == 12
        for row in rows:
            expected = data["scenarios"][row["scenario"]]["policies"][row["policy"]]
            for metric in ("mean_cost_cents", "p95_cost_cents", "worst_5pct_mean_cost_cents",
                           "aggregate_fill_rate", "service_failure_probability"):
                assert float(row[metric]) == expected[metric], (row, metric)
            assert int(row["eligible_episodes"]) == expected["service_eligible_episodes"]
            assert float(row["service_target"]) == data["service_target"]

        passed = run(path, "--policy", "buffered_target", "--max-failure-prob", "1")
        assert passed.returncode == 0, passed.stderr
        assert len(list(csv.DictReader(io.StringIO(passed.stdout)))) == 4
        assert run(path, "--policy", "no_order", "--max-failure-prob", "0").returncode == 3
        assert run(path, "--policy", "nonexistent").returncode == 2
        assert run(path, "--max-failure-prob", "0.5").returncode == 2
        path.write_text("not json", encoding="utf-8")
        assert run(path).returncode == 2
        data["scenarios"]["nominal"]["policies"]["buffered_target"]["aggregate_fill_rate"] = 1.1
        path.write_text(json.dumps(data), encoding="utf-8")
        assert run(path).returncode == 2
    print("Python/C# report parity and service gate checks passed.")


if __name__ == "__main__":
    main()
