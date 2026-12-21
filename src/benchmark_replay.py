"""Measure complete Monte Carlo report latency with Python and Rust backends."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import median
import time

from .risk_analysis import run_stress_test


def measure(kernel: Path, episodes: int, repeats: int, workers: int) -> dict:
    if not 2 <= episodes <= 2000 or not 1 <= repeats <= 10 or not 2 <= workers <= 64:
        raise ValueError("episodes 2..2000, repeats 1..10, workers 2..64 required")
    settings = dict(episodes=episodes, bootstrap_samples=100, seed=200_000)
    backends = {"python": {}, "rust_serial": {"kernel": kernel, "workers": 1},
                "rust_parallel": {"kernel": kernel, "workers": workers}}
    reference = run_stress_test(**settings)["scenarios"]
    # Warm all three backends and check report parity, not merely aggregate cost.
    for opts in backends.values():
        if run_stress_test(**settings, **opts)["scenarios"] != reference:
            raise RuntimeError("backend results differ")
    samples: dict[str, list[float]] = {name: [] for name in backends}
    for i in range(repeats):
        # Rotate starting position to mitigate fixed ordering bias.
        names = list(backends)
        offset = i % len(names)
        for name in names[offset:] + names[:offset]:
            start = time.perf_counter()
            report = run_stress_test(**settings, **backends[name])
            elapsed = time.perf_counter() - start
            if report["scenarios"] != reference:
                raise RuntimeError("backend results differ")
            samples[name].append(elapsed)
    return {
        "settings": settings, "parallel_workers": workers, "exact_report_parity": True,
        "policy_episodes_per_run": episodes * 4 * 3,
        "scope": "end-to-end report; includes RNG, subprocess, transport, simulation and bootstrap",
        "metrics": {name: {"seconds": values, "median_seconds": median(values)}
                    for name, values in samples.items()},
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kernel", type=Path, required=True)
    p.add_argument("--episodes", type=int, default=400)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    print(json.dumps(measure(a.kernel, a.episodes, a.repeats, a.workers), indent=2))


if __name__ == "__main__":
    main()
