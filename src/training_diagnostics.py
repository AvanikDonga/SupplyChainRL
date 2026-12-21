"""Deterministic policy behavior and cost diagnostics on matched validation episodes."""
from __future__ import annotations

from collections import Counter
from typing import Iterable

from .inventory import Config, Inventory
from .policy_eval import Policy


def validation_seeds(*, train_seeds: Iterable[int], eval_start: int, episodes: int,
                     validation_start: int, validation_episodes: int,
                     diagnostic_interval: int) -> list[int]:
    if type(diagnostic_interval) is not int or diagnostic_interval < 0:
        raise ValueError("diagnostic interval must be a nonnegative integer")
    if diagnostic_interval == 0:
        return []
    if (type(validation_start) is not int or validation_start < 0
            or type(validation_episodes) is not int or validation_episodes < 1
            or validation_start + validation_episodes > 2**32):
        raise ValueError("invalid validation seed range")
    end = validation_start + validation_episodes
    if max(validation_start, eval_start) < min(end, eval_start + episodes):
        raise ValueError("validation and evaluation seed ranges overlap")
    if any(validation_start <= seed < end for seed in train_seeds):
        raise ValueError("validation range overlaps a training initialization seed")
    return list(range(validation_start, end))


def diagnose_policy(config: Config, policy: Policy, seeds: Iterable[int]) -> dict:
    """Summarize deterministic policy rollouts without modifying the training environment."""
    seeds = list(seeds)
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("nonempty unique seeds required")
    actions: Counter[int] = Counter()
    costs = {"holding": 0, "shortage": 0, "ordering": 0}
    stock_sum = demand = served = ordered = lost_periods = periods = 0
    for seed in seeds:
        env = Inventory(config, seed)
        obs = env.observation()
        done = False
        while not done:
            action = policy(obs)
            obs, reward, done, info = env.step(action)
            actions[action] += 1
            periods += 1
            ordered += action
            stock_sum += env.stock
            demand += info["demand"]
            served += info["served"]
            lost_periods += int(info["lost"] > 0)
            holding = env.stock * config.holding
            shortage = info["lost"] * config.shortage
            ordering = info["order_cost"]
            if holding + shortage + ordering != -reward:
                raise RuntimeError("diagnostic cost decomposition does not match simulator")
            for name, value in (("holding", holding), ("shortage", shortage), ("ordering", ordering)):
                costs[name] += value
    return {
        "episodes": len(seeds),
        "periods": periods,
        "mean_episode_cost_cents": sum(costs.values()) / len(seeds),
        "mean_episode_cost_components_cents": {k: v / len(seeds) for k, v in costs.items()},
        "action_counts": {str(k): v for k, v in sorted(actions.items())},
        "mean_order_units": ordered / periods,
        "zero_order_fraction": actions[0] / periods,
        "max_order_fraction": actions[config.max_order] / periods,
        "mean_end_period_stock_units": stock_sum / periods,
        "lost_sales_period_fraction": lost_periods / periods,
        "unit_fill_rate": served / demand if demand else None,
        "total_lost_units": demand - served,
    }
