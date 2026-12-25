"""Keep source-distribution versions and documented release title aligned."""
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ReleaseVersionTests(unittest.TestCase):
    def test_version_surfaces_agree(self):
        # Python 3.10 has no stdlib tomllib; these version lines are deliberately simple.
        def version_line(path):
            text = (ROOT / path).read_text(encoding="utf-8")
            return re.search(r'^version = "([0-9]+\.[0-9]+\.[0-9]+)"$', text, re.M).group(1)

        version = version_line("pyproject.toml")
        self.assertEqual(version_line("rust/inventory-kernel/Cargo.toml"), version)
        package = json.loads((ROOT / "dashboard/package.json").read_text())
        lock = json.loads((ROOT / "dashboard/package-lock.json").read_text())
        self.assertEqual(package["version"], version)
        self.assertEqual(lock["version"], version)
        self.assertEqual(lock["packages"][""]["version"], version)
        api = (ROOT / "src/api.py").read_text(encoding="utf-8")
        self.assertEqual(re.search(r'^\s*version="([^"]+)",$', api, re.M).group(1), version)
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(re.search(r'^## ([0-9]+\.[0-9]+\.[0-9]+) — ', changelog, re.M).group(1), version)
        self.assertIn(f"Version {version} is", (ROOT / "README.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
