"""Prepare a private, history-free candidate from an explicitly listed Git tree."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess

ALLOWLIST = "release/source-files.txt"
MAX_BYTES = 2_000_000
# High-confidence indicators only. Never print matching content.
INDICATORS = {
    "private-key-header": re.compile(rb"-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----"),
    "github-token": re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9_]{30,}|github_pat_[A-Za-z0-9_]{50,})\b"),
    "aws-access-key": re.compile(rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "embedded-url-credentials": re.compile(rb"https?://[^\s/:@]+:[^\s/@]+@"),
}
DENIED_SUFFIXES = {".ipynb", ".zip", ".pt", ".pth", ".pkl", ".onnx", ".sqlite",
                   ".sqlite3", ".db", ".pem", ".key", ".env"}
DENIED_PARTS = {".git", ".venv", "node_modules", "__pycache__", "target",
                "dist", "runs", "data", "data_processed", "reports"}


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def valid_path(name: str) -> None:
    path = PurePosixPath(name)
    if (not name or path.is_absolute() or name != path.as_posix()
            or "\\" in name or any(ord(ch) < 32 for ch in name)
            or any(p.lower() in DENIED_PARTS or p in (".", "..") for p in path.parts)
            or path.suffix.lower() in DENIED_SUFFIXES or path.name.lower().startswith(".env")):
        raise ValueError(f"disallowed release path: {name!r}")


def collect(repo: Path, revision: str) -> tuple[str, dict[str, bytes]]:
    # Resolve once; subsequent commands use only the resulting object ID.
    commit = git(repo, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    tree = {}
    for entry in git(repo, "ls-tree", "-r", "-z", "--full-tree", commit).split(b"\0"):
        if not entry:
            continue
        header, raw_path = entry.split(b"\t", 1)
        mode, kind, oid = header.decode("ascii").split()
        name = raw_path.decode("utf-8")
        valid_path(name)
        if mode != "100644" or kind != "blob":
            raise ValueError(f"non-regular release entry or executable mode: {name!r}")
        tree[name] = oid
    if ALLOWLIST not in tree:
        raise ValueError("release candidate has no source-file list")
    listing = git(repo, "cat-file", "blob", tree[ALLOWLIST]).decode("utf-8").splitlines()
    if len(listing) != len(set(listing)) or any(not name for name in listing):
        raise ValueError("invalid source-file list")
    for name in listing:
        valid_path(name)
    if set(listing) != set(tree):
        raise ValueError(f"release file list mismatch: unlisted={sorted(set(tree)-set(listing))!r}, "
                         f"missing={sorted(set(listing)-set(tree))!r}")
    contents = {}
    for name, oid in sorted(tree.items()):
        if int(git(repo, "cat-file", "-s", oid)) > MAX_BYTES:
            raise ValueError(f"release blob exceeds size budget: {name!r}")
        raw = git(repo, "cat-file", "blob", oid)
        raw.decode("utf-8")
        if b"\0" in raw:
            raise ValueError(f"binary release blob: {name!r}")
        for rule, pattern in INDICATORS.items():
            if pattern.search(raw):
                raise ValueError(f"possible secret ({rule}) in {name!r}")
        contents[name] = raw
    return commit, contents


def export(repo: Path, revision: str, output: Path | None = None) -> dict:
    commit, contents = collect(repo, revision)
    manifest = {
        "source_commit": commit,
        "status": "private review candidate; not authorization to distribute",
        "files": [{"path": name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                  for name, raw in contents.items()],
    }
    if output is not None:
        root = output.resolve()
        repository = Path(git(repo, "rev-parse", "--show-toplevel").decode().strip()).resolve()
        if root == repository or repository in root.parents:
            raise ValueError("export must be outside the source checkout")
        # No existing directories or symlink destinations; do not overwrite.
        if output.is_symlink() or root.exists():
            raise FileExistsError(str(output))
        root.mkdir()
        source = root / "source"
        source.mkdir()
        for name, raw in contents.items():
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--commit", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--output", type=Path, help="new private directory outside the checkout")
    args = parser.parse_args()
    try:
        manifest = export(args.repo, args.commit, args.output)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(f"Candidate: {manifest['source_commit']} ({len(manifest['files'])} files). "
          "Manual confidentiality and rights review still required.")


if __name__ == "__main__":
    main()
