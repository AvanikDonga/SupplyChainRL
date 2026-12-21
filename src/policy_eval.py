"""Matched-scenario evaluation of inventory policies on the synthetic simulator."""
from __future__ import annotations

import argparse
import json
from statistics import mean, stdev
from typing import Callable, Iterable

from .inventory import Config, Inventory

Policy = Callable[[tuple[int, ...]], int]


def no_order(_: tuple[int, ...]) -> int:
    return 0


def order_up_to(config: Config, target: int) -> Policy:
    """Order against nominal requested inventory position, not future receipts."""
    if type(target) is not int or target < 0:
        raise ValueError("target must be a nonnegative integer")

    def policy(obs: tuple[int, ...]) -> int:
        _, stock, _, *pipeline = obs
        return min(config.max_order, max(0, target - stock - sum(pipeline)))
    return policy


def evaluate_policy(config: Config, policy: Policy, seeds: Iterable[int]) -> dict:
    seeds = list(seeds)
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("evaluation requires nonempty unique seeds")
    episodes = []
    for seed in seeds:
        env = Inventory(config, seed)
        obs = env.observation()
        cost = demand = served = lost = ordered = 0
        done = False
        while not done:
            action = policy(obs)
            obs, reward, done, info = env.step(action)
            cost -= reward
            demand += info["demand"]
            served += info["served"]
            lost += info["lost"]
            ordered += action
        episodes.append(dict(seed=seed, cost_cents=cost, demand=demand,
                             served=served, lost=lost, ordered=ordered))
    total_demand = sum(e["demand"] for e in episodes)
    costs = [e["cost_cents"] for e in episodes]
    return {
        "episodes": episodes,
        "mean_cost_cents": mean(costs),
        "cost_sample_std_cents": stdev(costs) if len(costs) > 1 else None,
        "unit_fill_rate": sum(e["served"] for e in episodes) / total_demand
                          if total_demand else None,
        "total_lost_units": sum(e["lost"] for e in episodes),
    }


def compare(config: Config, policies: dict[str, Policy], seeds: Iterable[int]) -> dict:
    """Use the same exogenous draws (matched seeds) for every policy."""
    seeds = list(seeds)
    if not policies:
        raise ValueError("at least one policy required")
    return {name: evaluate_policy(config, policy, seeds) for name, policy in policies.items()}


def baseline_policies(config: Config) -> dict[str, Policy]:
    # Heuristic target is fixed before evaluation from the scenario's configured
    # average demand and lead time; it is not fitted to the held-out outcomes.
    target = (config.max_demand * (config.lead_time + 2) + 1) // 2
    return {"no_order": no_order, "order_up_to": order_up_to(config, target)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eval-start", type=int, default=100_000)
    parser.add_argument("--episodes", type=int, default=20)
    args = parser.parse_args()
    config = Config()
    try:
        results = compare(config, baseline_policies(config),
                          range(args.eval_start, args.eval_start + args.episodes))
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
