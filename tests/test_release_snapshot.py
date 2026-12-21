from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.release_snapshot import ALLOWLIST, export


class ReleaseSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        (self.repo / "README.md").write_text("clean\n")
        self.listing = self.repo / ALLOWLIST
        self.listing.parent.mkdir()
        self.listing.write_text("README.md\n" + ALLOWLIST + "\n")
        # An old tracked notebook must not be exported from history.
        (self.repo / "old.ipynb").write_text("old confidential fixture")
        self.commit()
        (self.repo / "old.ipynb").unlink()
        self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], stderr=subprocess.STDOUT)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")

    def test_committed_tree_only(self):
        (self.repo / "README.md").write_text("dirty")
        (self.repo / "untracked.txt").write_text("untracked")
        out = self.root / "candidate"
        manifest = export(self.repo, "HEAD", out)
        self.assertEqual((out / "source/README.md").read_text(), "clean\n")
        self.assertFalse((out / "source/.git").exists())
        self.assertFalse((out / "source/old.ipynb").exists())
        self.assertFalse((out / "source/untracked.txt").exists())
        self.assertEqual(len(manifest["files"]), 2)
        self.assertTrue((out / "manifest.json").is_file())
        with self.assertRaises(FileExistsError):
            export(self.repo, "HEAD", out)
        with self.assertRaises(ValueError):
            export(self.repo, "HEAD", self.repo / "candidate")

    def test_unlisted_file_rejected(self):
        (self.repo / "extra.txt").write_text("new")
        self.commit()
        with self.assertRaisesRegex(ValueError, "file list mismatch"):
            export(self.repo, "HEAD")

    def test_secret_indicator_does_not_echo_content(self):
        secret = "gh" + "p_" + "a" * 36
        (self.repo / "README.md").write_text(secret)
        self.commit()
        with self.assertRaisesRegex(ValueError, "possible secret") as error:
            export(self.repo, "HEAD")
        self.assertNotIn(secret, str(error.exception))

    def test_denied_tracked_notebook(self):
        (self.repo / "old.ipynb").write_text("fixture")
        self.listing.write_text(self.listing.read_text() + "old.ipynb\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "disallowed release path"):
            export(self.repo, "HEAD")

    def test_symlink_is_rejected(self):
        (self.repo / "README.md").unlink()
        (self.repo / "README.md").symlink_to("release/source-files.txt")
        self.commit()
        with self.assertRaisesRegex(ValueError, "non-regular release entry"):
            export(self.repo, "HEAD")
