import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from src.benchmark_optimization import measure
from scripts.render_optimization_benchmark import render


def identical_backend(config, targets, *, episodes, kernel=None, workers=1, **settings):
    """Test double for benchmark orchestration, not native performance."""
    return {
        "backend": "rust_replay" if kernel else "python",
        "workers": workers, "selected_tuning": {"target_units": targets[-1]},
        "candidates": list(targets), "held_out": {"cost": 10},
    }


class OptimizationBenchmarkTests(unittest.TestCase):
    @patch("src.benchmark_optimization.optimize_targets", side_effect=identical_backend)
    @patch("src.benchmark_optimization.perf_counter_ns", side_effect=range(0, 1000, 10))
    def test_contract_and_rotated_order(self, clock, optimizer):
        result = measure(Path("fake"), profiles=["small"], repeats=3, workers=[2])
        profile = result["profiles"]["small"]
        self.assertTrue(profile["exact_report_parity"])
        self.assertEqual(profile["simulated_episode_steps"], (6 + 1) * 20 * 30)
        self.assertEqual(profile["selected_target_units"], 50)
        self.assertEqual(result["repeats"], 3)
        self.assertEqual(result["warmups_per_backend"], 1)
        for metrics in profile["metrics"].values():
            self.assertEqual(metrics["samples_ns"], [10, 10, 10])
            self.assertEqual(metrics["median_ns"], 10)
            self.assertEqual(metrics["python_to_backend_ratio"], 1)
        self.assertEqual([c.kwargs.get("kernel") is None for c in optimizer.call_args_list],
                         [True, False, False, True, False, False,
                          False, False, True, False, True, False])
        self.assertEqual([c.kwargs.get("workers", 1) for c in optimizer.call_args_list],
                         [1, 1, 2, 1, 1, 2, 1, 2, 1, 2, 1, 1])

    def test_validation(self):
        for opts in ({"profiles": []}, {"profiles": ["unknown"]},
                     {"profiles": ["small", "small"]}, {"repeats": True},
                     {"repeats": 0}, {"workers": []}, {"workers": [2, 2]},
                     {"workers": [1]}, {"workers": [65]}, {"workers": [True]}):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                measure(Path("fake"), **opts)

    def test_measured_mismatch_is_rejected(self):
        calls = 0

        def inconsistent(*args, **kwargs):
            nonlocal calls
            calls += 1
            report = identical_backend(*args, **kwargs)
            if calls == 5:  # serial Rust measured run, after all warmups
                report["held_out"] = {"cost": 11}
            return report

        with patch("src.benchmark_optimization.optimize_targets", side_effect=inconsistent):
            with self.assertRaisesRegex(RuntimeError, "report mismatch"):
                measure(Path("fake"), profiles=["small"], repeats=1, workers=[2])

    def test_published_plot_is_reproducible(self):
        root = Path(__file__).resolve().parents[1] / "docs/benchmarks/2026-12-22-optimization"
        report = json.loads((root / "results.json").read_text(encoding="utf-8"))
        self.assertEqual(render(report), (root / "scaling.svg").read_text(encoding="utf-8"))
        report["profiles"]["large"]["metrics"]["rust_2"]["python_to_backend_ratio"] *= 2
        with self.assertRaisesRegex(ValueError, "inconsistent reported ratio"):
            render(report)

    def test_real_kernel(self):
        path = os.environ.get("INVENTORY_KERNEL")
        if not path:
            if os.environ.get("REQUIRE_INTEGRATIONS") == "1":
                self.fail("INVENTORY_KERNEL missing in required integration run")
            self.skipTest("Rust executable unavailable")
        result = measure(Path(path), profiles=["small"], repeats=1, workers=[2, 4])
        profile = result["profiles"]["small"]
        self.assertTrue(profile["exact_report_parity"])
        self.assertEqual(set(profile["metrics"]), {"python", "rust_1", "rust_2", "rust_4"})
        for metrics in profile["metrics"].values():
            self.assertGreater(metrics["median_ns"], 0)
            self.assertGreater(metrics["python_to_backend_ratio"], 0)


if __name__ == "__main__":
    unittest.main()
