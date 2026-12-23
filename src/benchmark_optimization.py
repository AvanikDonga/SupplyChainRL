"""Benchmark complete inventory target searches with exact backend parity."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
from time import perf_counter_ns

from .inventory import Config
from .policy_optimization import optimize_targets

PROFILES = {
    "small": (Config(), tuple(range(0, 51, 10)), 20),
    "medium": (Config(horizon=60, max_demand=12, supplier_fill_prob=0.6,
                      lead_time=3), tuple(range(0, 76, 5)), 100),
    "large": (Config(horizon=90, max_demand=12, supplier_fill_prob=0.6,
                     lead_time=3), tuple(range(0, 101, 4)), 200),
}


def measure(kernel: Path, *, profiles=("small", "medium", "large"),
            repeats: int = 3, workers=(2, 4, 8)) -> dict:
    """Time entire searches, excluding warmups and equality assertions."""
    profiles, workers = tuple(profiles), tuple(workers)
    if (not profiles or any(p not in PROFILES for p in profiles)
            or len(set(profiles)) != len(profiles)):
        raise ValueError("provide unique known workload profiles")
    if type(repeats) is not int or not 1 <= repeats <= 10:
        raise ValueError("repeats must be an integer in [1, 10]")
    if (not 1 <= len(workers) <= 4 or any(type(w) is not int or not 2 <= w <= 64
                                         for w in workers)
            or len(set(workers)) != len(workers)):
        raise ValueError("provide 1–4 distinct parallel worker counts in [2, 64]")
    backends = {"python": {}, "rust_1": {"kernel": kernel, "workers": 1}}
    backends.update({f"rust_{w}": {"kernel": kernel, "workers": w} for w in workers})
    names = list(backends)
    settings = dict(service_target=0.9, tuning_seed=300_000, test_seed=400_000)
    results = {}
    for profile in profiles:
        config, targets, episodes = PROFILES[profile]

        def run(name: str) -> dict:
            return optimize_targets(config, list(targets), episodes=episodes,
                                    **settings, **backends[name])

        def verify(report: dict, name: str, reference: dict) -> None:
            expected = dict(reference, backend="python" if name == "python"
                            else "rust_replay", workers=backends[name].get("workers", 1))
            if report != expected:
                raise RuntimeError(f"backend report mismatch: {profile}/{name}")

        # One untimed run per backend, including the Python reference.
        reference = run("python")
        verify(reference, "python", reference)
        for name in names[1:]:
            verify(run(name), name, reference)
        samples = {name: [] for name in names}
        for repeat in range(repeats):
            offset = repeat % len(names)
            for name in names[offset:] + names[:offset]:
                start = perf_counter_ns()
                report = run(name)
                elapsed = perf_counter_ns() - start
                verify(report, name, reference)
                if elapsed <= 0:
                    raise RuntimeError("nonpositive benchmark duration")
                samples[name].append(elapsed)
        selected = reference["selected_tuning"]
        simulations = (len(targets) + int(selected is not None)) * episodes
        median_python = median(samples["python"])
        results[profile] = {
            "config": asdict(config), "targets": list(targets),
            "episodes_per_evaluation": episodes, **settings,
            "selected_target_units": selected["target_units"] if selected else None,
            "simulated_episode_steps": simulations * config.horizon,
            "exact_report_parity": True,
            "metrics": {name: {
                "samples_ns": values, "median_ns": median(values),
                "python_to_backend_ratio": median_python / median(values),
            } for name, values in samples.items()},
        }
    return {
        "schema_version": 1,
        "scope": "end-to-end synthetic target search including trace generation, "
                 "process startup, transport, simulation and report aggregation",
        "environment": {"python_version": platform.python_version(),
                        "os": platform.system(), "architecture": platform.machine(),
                        "logical_cpu_count": os.cpu_count()},
        "repeats": repeats, "warmups_per_backend": 1,
        "parallel_workers": list(workers), "profiles": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True, type=Path)
    parser.add_argument("--profiles", nargs="+", choices=list(PROFILES), default=list(PROFILES))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--workers", type=int, nargs="+", default=[2, 4, 8])
    args = parser.parse_args()
    try:
        report = measure(args.kernel, profiles=args.profiles, repeats=args.repeats,
                         workers=args.workers)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
