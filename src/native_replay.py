"""Replay seeded inventory scenarios using the parallel Rust episode engine."""
from __future__ import annotations

from pathlib import Path
import random
import subprocess
from typing import Iterable

from .inventory import Config, LIMIT, bounded

MAX_EPISODES = 20_000
MAX_PERIODS = 2_000_000


def scenario_trace(config: Config, seed: int) -> tuple[tuple[int, int], ...]:
    """Same RNG call ordering as Inventory.step, independent of policy actions."""
    rng = random.Random(seed)
    return tuple((int(rng.random() < config.supplier_fill_prob),
                  rng.randint(0, config.max_demand)) for _ in range(config.horizon))


def replay_batch(executable: str | Path, config: Config, target: int,
                 seeds: Iterable[int], *, workers: int = 1) -> list[dict]:
    bounded(target, "target")
    bounded(workers, "workers", 1, 64)
    seeds = list(seeds)
    if (not seeds or len(seeds) > MAX_EPISODES or any(type(s) is not int for s in seeds)
            or len(set(seeds)) != len(seeds) or len(seeds) * config.horizon > MAX_PERIODS):
        raise ValueError("unique integer seeds and supported episode/period count required")

    header = (config.initial_stock, config.max_order, config.max_demand, config.lead_time,
              config.holding, config.shortage, config.unit_order, config.fixed_order,
              target, config.horizon)
    lines, demands = [], []
    for seed in seeds:
        trace = scenario_trace(config, seed)
        demands.append(sum(demand for _, demand in trace))
        lines.append(" ".join(map(str, (*header, *(v for pair in trace for v in pair)))))
    completed = subprocess.run(
        [str(Path(executable).resolve()), "--replay", str(workers)],
        input="\n".join(lines) + "\n", text=True, capture_output=True, check=True, timeout=60,
    )
    output = completed.stdout.splitlines()
    if len(output) != len(seeds):
        raise RuntimeError("native replay returned incorrect episode count")

    rows = []
    for seed, expected_demand, line in zip(seeds, demands, output):
        try:
            cost, demand, served, lost, ordered = map(int, line.split())
            bounded(cost, "cost", high=3 * LIMIT * LIMIT * config.horizon)
            bounded(demand, "demand", high=config.horizon * config.max_demand)
            bounded(served, "served", high=demand)
            bounded(lost, "lost", high=demand)
            bounded(ordered, "ordered", high=config.horizon * config.max_order)
            if demand != expected_demand or served + lost != demand:
                raise ValueError("episode conservation or demand mismatch")
        except ValueError as exc:
            raise RuntimeError(f"native replay returned invalid metrics: {exc}") from exc
        rows.append(dict(seed=seed, cost_cents=cost, demand=demand,
                         served=served, lost=lost, ordered=ordered))
    return rows
