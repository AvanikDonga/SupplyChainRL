"""Seeded discrete demand and lead-time scenarios for daily inventory."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import random

from .inventory import bounded
from .multi_period_inventory import (
    MAX_HORIZON, MAX_LEAD_TIME, DayResult, MultiPeriodInventory, ScheduleConfig,
    State, _object, config_from_json, simulate_schedule,
)
from .procurement import MAX_INPUT_BYTES, decode_procurement_json

MAX_SEED = 2**53 - 1
MAX_OUTCOMES = 366


@dataclass(frozen=True)
class Distribution:
    """Explicit integer outcomes with positive relative integer weights."""
    outcomes: tuple[tuple[int, int], ...]

    def __post_init__(self):
        if type(self.outcomes) is not tuple or not 1 <= len(self.outcomes) <= MAX_OUTCOMES:
            raise ValueError("distribution requires 1–366 outcome pairs")
        seen = set()
        for pair in self.outcomes:
            if type(pair) is not tuple or len(pair) != 2:
                raise ValueError("outcomes must be (value, weight) tuples")
            value, weight = pair
            bounded(value, "outcome value")
            bounded(weight, "outcome weight", 1)
            if value in seen:
                raise ValueError("duplicate outcome value")
            seen.add(value)
        # Canonical ordering makes input order irrelevant to the seeded draws.
        object.__setattr__(self, "outcomes", tuple(sorted(self.outcomes)))

    def sample(self, rng: random.Random) -> int:
        # Integer draws avoid floating-point rounding of small probabilities.
        draw = rng.randrange(sum(weight for _, weight in self.outcomes))
        for value, weight in self.outcomes:
            if draw < weight:
                return value
            draw -= weight
        raise AssertionError("unreachable distribution draw")


@dataclass(frozen=True)
class Outcome:
    demand: int
    lead_time: int


def _stream(seed: int, name: str) -> random.Random:
    key = hashlib.sha256(f"daily-inventory-v1:{seed}:{name}".encode("ascii")).digest()
    return random.Random(int.from_bytes(key, "big"))


def generate_scenario(horizon: int, demand: Distribution, lead_time: Distribution,
                      *, seed: int) -> tuple[Outcome, ...]:
    """Sample both exogenous outcomes for every day, regardless of order quantity."""
    bounded(horizon, "horizon", 1, MAX_HORIZON)
    bounded(seed, "seed", 0, MAX_SEED)
    if not isinstance(demand, Distribution) or not isinstance(lead_time, Distribution):
        raise ValueError("demand and lead_time must be Distribution objects")
    for value, _ in lead_time.outcomes:
        bounded(value, "lead time outcome", 1, MAX_LEAD_TIME)
    demand_rng, lead_rng = _stream(seed, "demand"), _stream(seed, "lead-time")
    return tuple(Outcome(demand.sample(demand_rng), lead_time.sample(lead_rng))
                 for _ in range(horizon))


class StochasticInventory:
    """Online seeded wrapper; only observed inventory state is exposed to policies.

    The sampled lead time becomes known after a positive order is placed.
    Full delivery is still assumed. An invalid step cannot consume an outcome.
    """
    def __init__(self, config: ScheduleConfig, demand: Distribution,
                 lead_time: Distribution, *, seed: int):
        self.config = config
        self.demand_distribution = demand
        self.lead_time_distribution = lead_time
        self._engine = MultiPeriodInventory(config)
        bounded(seed, "seed", 0, MAX_SEED)
        self.reset(seed)

    def reset(self, seed: int | None = None) -> State:
        """Repeat the current seed by default; pass another seed for a new episode."""
        resolved = self._seed if seed is None else seed
        scenario = generate_scenario(self.config.horizon, self.demand_distribution,
                                     self.lead_time_distribution, seed=resolved)
        self._seed, self._scenario = resolved, scenario
        return self._engine.reset()

    def observation(self) -> State:
        return self._engine.observation()

    @property
    def done(self) -> bool:
        return self._engine.done

    def step(self, order_units: int) -> DayResult:
        if self.done:
            raise RuntimeError("episode finished; reset before stepping again")
        outcome = self._scenario[self.observation().next_day - 1]
        return self._engine.step(order_units, lead_time=outcome.lead_time, demand=outcome.demand)


def _distribution(data: object, name: str) -> Distribution:
    if not isinstance(data, list) or not 1 <= len(data) <= MAX_OUTCOMES:
        raise ValueError(f"{name} must be a list of 1–366 outcomes")
    pairs = []
    for row in data:
        row = _object(row, {"value", "weight"}, name)
        pairs.append((row["value"], row["weight"]))
    return Distribution(tuple(pairs))


def simulate_stochastic_schedule(data: object) -> dict:
    """Sample a reproducible scenario and replay a fixed vector of order quantities."""
    data = _object(data, {"config", "demand", "lead_time", "seed", "orders"}, "input")
    config = config_from_json(data["config"])
    orders = data["orders"]
    if not isinstance(orders, list) or len(orders) != config.horizon:
        raise ValueError("orders length must equal horizon")
    for order in orders:
        bounded(order, "order_units", 0, config.max_order)
    demand = _distribution(data["demand"], "demand")
    lead = _distribution(data["lead_time"], "lead_time")
    outcomes = generate_scenario(config.horizon, demand, lead, seed=data["seed"])
    schedule = [{"order_units": order, "demand": outcome.demand, "lead_time": outcome.lead_time}
                for order, outcome in zip(orders, outcomes)]
    replay = simulate_schedule({"config": data["config"], "schedule": schedule})
    return {"schema_version": 1, "kind": "stochastic_inventory_schedule",
            "scenario_version": 1, "seed": data["seed"], "schedule": schedule, "replay": replay}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSON stochastic schedule file")
    args = parser.parse_args()
    try:
        with open(args.input, "rb") as file:
            raw = file.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("input exceeds 1 MB")
        report = simulate_stochastic_schedule(decode_procurement_json(raw))
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
