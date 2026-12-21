"""Benchmark the Python reference and native Rust batch settlement interface."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
import random
import subprocess
from statistics import median
import time
from typing import Callable

from .inventory import LIMIT, Settlement, settle
from .rust_bridge import settle_batch


def workload(rows: int, seed: int) -> list[tuple[int, int, int, int]]:
    if type(rows) is not int or not 1 <= rows <= 200_000:
        raise ValueError("rows must be an integer from 1 to 200000")
    rng = random.Random(seed)
    return [
        (rng.randrange(LIMIT + 1), rng.randrange(LIMIT + 1),
         rng.randrange(101), rng.randrange(1001))
        for _ in range(rows)
    ]


def benchmark(executable: Path, *, rows: int = 20_000, repeats: int = 5,
              seed: int = 42, warmups: int = 1,
              native: Callable[..., list[Settlement]] = settle_batch) -> dict:
    if type(repeats) is not int or not 1 <= repeats <= 30:
        raise ValueError("repeats must be an integer from 1 to 30")
    if type(warmups) is not int or not 0 <= warmups <= 10:
        raise ValueError("warmups must be an integer from 0 to 10")
    inputs = workload(rows, seed)

    def python_run():
        return [settle(*row) for row in inputs]

    def rust_run():
        return native(executable, inputs)

    expected = python_run()

    def checked(task):
        start = time.perf_counter_ns()
        result = task()
        elapsed = time.perf_counter_ns() - start
        if result != expected:
            raise RuntimeError("settlement results differ from the Python reference")
        return elapsed

    for _ in range(warmups):
        checked(python_run)
        checked(rust_run)

    timings: dict[str, list[int]] = {"python": [], "rust_batch": []}
    # Alternate ordering to reduce systematic first/second-run bias.
    for repeat in range(repeats):
        methods = [("python", python_run), ("rust_batch", rust_run)]
        if repeat % 2:
            methods.reverse()
        for name, task in methods:
            timings[name].append(checked(task))

    metrics = {}
    for name, samples in timings.items():
        elapsed = median(samples) / 1_000_000_000
        metrics[name] = {
            "samples_ns": samples,
            "median_seconds": elapsed,
            "median_rows_per_second": rows / elapsed if elapsed > 0 else None,
        }
    rust_seconds = metrics["rust_batch"]["median_seconds"]
    return {
        "rows": rows, "seed": seed, "warmups": warmups, "repeats": repeats,
        "exact_parity": True,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "native_executable_name": executable.name,
        "metrics": metrics,
        "python_to_rust_median_time_ratio": (
            metrics["python"]["median_seconds"] / rust_seconds if rust_seconds > 0 else None
        ),
        "scope": ("end-to-end local settlement batch, including native process startup, "
                  "text serialization, parsing and output validation; not training or live inference"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--rows", type=int, default=20_000)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--warmups", type=int, default=1)
    args = parser.parse_args()
    try:
        result = benchmark(args.kernel, rows=args.rows, repeats=args.repeats,
                           seed=args.seed, warmups=args.warmups)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
