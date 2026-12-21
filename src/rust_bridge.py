"""Invoke the Rust settlement kernel in batches, without native Python extensions."""
from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Iterable

from .inventory import LIMIT, Settlement, bounded


def settle_batch(executable: str | Path,
                 rows: Iterable[tuple[int, int, int, int]]) -> list[Settlement]:
    batch = list(rows)
    for row in batch:
        if len(row) != 4:
            raise ValueError("expected four integers per row")
        for v in row:
            bounded(v, "kernel input")
    completed = subprocess.run(
        [str(Path(executable).resolve())],
        input="".join(" ".join(map(str, row)) + "\n" for row in batch),
        text=True, capture_output=True, check=True, timeout=30,
    )
    lines = completed.stdout.splitlines()
    if len(lines) != len(batch):
        raise RuntimeError("kernel returned unexpected row count")
    output = []
    for index, line in enumerate(lines, 1):
        parts = line.split()
        try:
            if len(parts) != 4:
                raise ValueError("expected four result columns")
            served, lost, stock, cost = map(int, parts)
            for value in (served, lost, stock):
                bounded(value, "kernel output")
            bounded(cost, "kernel cost", high=LIMIT * LIMIT)
        except ValueError as exc:
            raise RuntimeError(f"invalid kernel result at row {index}: {exc}") from exc
        output.append(Settlement(served, lost, stock, cost))
    return output
