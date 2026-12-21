import subprocess
import unittest
from unittest.mock import patch

from src.inventory import LIMIT, Settlement
from src.rust_bridge import settle_batch


class RustBridgeContractTests(unittest.TestCase):
    @patch("src.rust_bridge.subprocess.run")
    def test_valid_protocol(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, "3 4 0 320\n", "")
        self.assertEqual(settle_batch("kernel", [(3, 7, 5, 80)]),
                         [Settlement(3, 4, 0, 320)])

    @patch("src.rust_bridge.subprocess.run")
    def test_malformed_output_is_clear_error(self, run):
        for output in ("3 4 0\n", "3 x 0 320\n", "-1 4 0 320\n",
                       f"3 4 0 {LIMIT * LIMIT + 1}\n"):
            run.return_value = subprocess.CompletedProcess([], 0, output, "")
            with self.subTest(output=output), self.assertRaisesRegex(RuntimeError, "row 1"):
                settle_batch("kernel", [(3, 7, 5, 80)])

    @patch("src.rust_bridge.subprocess.run")
    def test_missing_or_extra_rows(self, run):
        for output in ("", "3 4 0 320\n3 4 0 320\n"):
            run.return_value = subprocess.CompletedProcess([], 0, output, "")
            with self.assertRaisesRegex(RuntimeError, "row count"):
                settle_batch("kernel", [(3, 7, 5, 80)])

    @patch("src.rust_bridge.subprocess.run")
    def test_invalid_input_never_launches_binary(self, run):
        with self.assertRaises(ValueError):
            settle_batch("kernel", [(-1, 7, 5, 80)])
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
