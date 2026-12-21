import os
from pathlib import Path
import unittest

from src.benchmark_kernel import benchmark, workload
from src.inventory import settle


class BenchmarkTests(unittest.TestCase):
    def test_workload_is_seeded_and_bounded(self):
        self.assertEqual(workload(100, 42), workload(100, 42))
        self.assertNotEqual(workload(100, 42), workload(100, 43))
        with self.assertRaises(ValueError):
            workload(0, 42)

    def test_report_contract_with_test_double(self):
        # This exercises report assembly, not native performance.
        result = benchmark(Path("test-double"), rows=20, repeats=2, warmups=0,
                           native=lambda _, rows: [settle(*row) for row in rows])
        self.assertTrue(result["exact_parity"])
        self.assertEqual(result["rows"], 20)
        self.assertEqual(len(result["metrics"]["rust_batch"]["samples_ns"]), 2)

    def test_mismatch_is_rejected(self):
        with self.assertRaises(RuntimeError):
            benchmark(Path("test-double"), rows=5, repeats=1, warmups=0,
                      native=lambda _, rows: [])

    def test_real_native_benchmark(self):
        path = os.environ.get("INVENTORY_KERNEL")
        if not path:
            if os.environ.get("REQUIRE_INTEGRATIONS") == "1":
                self.fail("INVENTORY_KERNEL missing in required integration run")
            self.skipTest("Native Rust executable unavailable")
        report = benchmark(Path(path), rows=200, repeats=2, warmups=1)
        self.assertTrue(report["exact_parity"])
        self.assertGreater(report["metrics"]["rust_batch"]["median_rows_per_second"], 0)


if __name__ == "__main__":
    unittest.main()
