"""Budget-safe discrete-action learning helpers and optional SB3 training."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean

from .budget_policy_eval import MAX_EPISODES, compare_baselines, baseline_policies
from .inventory import LIMIT, bounded
from .multi_period_inventory import _object
from .multi_sku_inventory import MAX_BUDGET, MAX_SKUS, BudgetSKU, PortfolioState, MultiSKUInventory, skus_from_json, _totals
from .procurement import MAX_INPUT_BYTES, decode_procurement_json
from .stochastic_inventory import MAX_SEED

MAX_ACTIONS = 256
MAX_TIMESTEPS = 100_000


def action_catalog(skus: tuple[BudgetSKU, ...], requests: object) -> tuple[tuple[int, ...], ...]:
    """Validate explicit action vectors; columns follow ascending SKU ID."""
    if (type(skus) is not tuple or not 1 <= len(skus) <= MAX_SKUS
            or any(not isinstance(sku, BudgetSKU) for sku in skus)
            or len({sku.sku_id for sku in skus}) != len(skus)):
        raise ValueError("provide 1–12 unique BudgetSKU objects as a tuple")
    ordered = sorted(skus, key=lambda sku: sku.sku_id)
    ids = {sku.sku_id for sku in ordered}
    if not isinstance(requests, list) or not 1 <= len(requests) <= MAX_ACTIONS:
        raise ValueError("actions must be a list of 1–256 joint requests")
    rows = []
    for row in requests:
        row = _object(row, ids, "action")
        for sku in ordered:
            bounded(row[sku.sku_id], "requested units", 0, sku.config.max_order)
        rows.append(tuple(row[sku.sku_id] for sku in ordered))
    if len(set(rows)) != len(rows) or tuple(0 for _ in ordered) not in rows:
        raise ValueError("actions must be unique and include a zero-order action")
    return tuple(rows)


def affordable_action_catalog(skus: tuple[BudgetSKU, ...], requests: object, *,
                              daily_budget_cents: int, episode_budget_cents: int) -> tuple[tuple[int, ...], ...]:
    """Remove requests that cannot ever execute in full under the initial caps.

    Preserve the original catalog order and zero request. Dynamic remaining
    budget and inventory-position constraints are still handled by projection.
    """
    catalog = action_catalog(skus, requests)
    bounded(daily_budget_cents, "daily_budget_cents", 0, MAX_BUDGET)
    bounded(episode_budget_cents, "episode_budget_cents", 0, MAX_BUDGET)
    cap = min(daily_budget_cents, episode_budget_cents)
    ordered = sorted(skus, key=lambda sku: sku.sku_id)
    return tuple(row for row in catalog if sum(
        units * sku.config.unit_order + (sku.config.fixed_order if units else 0)
        for sku, units in zip(ordered, row)) <= cap)


def project_action(skus: tuple[BudgetSKU, ...], state: PortfolioState,
                   request: tuple[int, ...]) -> dict[str, int]:
    """Clip request to inventory-position limits and both budgets, in SKU ID order."""
    ordered = sorted(skus, key=lambda sku: sku.sku_id)
    states = dict(state.items)
    if len(request) != len(ordered) or set(states) != {sku.sku_id for sku in ordered}:
        raise ValueError("request/state does not match SKU configuration")
    remaining = min(state.daily_budget_cents, state.remaining_episode_budget_cents)
    orders = {}
    for sku, units in zip(ordered, request):
        c = sku.config
        bounded(units, "requested units", 0, c.max_order)
        item = states[sku.sku_id]
        position = item.on_hand + sum(receipt.units for receipt in item.pending)
        units = min(units, max(0, LIMIT - position))
        if remaining < c.fixed_order:
            units = 0
        elif c.unit_order:
            units = min(units, (remaining - c.fixed_order) // c.unit_order)
        orders[sku.sku_id] = units
        if units:
            remaining -= units * c.unit_order + c.fixed_order
    return orders


def canonical_action_mask(skus: tuple[BudgetSKU, ...], state: PortfolioState,
                          catalog: tuple[tuple[int, ...], ...]) -> tuple[bool, ...]:
    """Keep one request index per distinct feasible projected order.

    Prefer a request that executes unchanged, otherwise the earliest index.
    The original indices and all reachable projected orders are preserved.
    This mask is state-dependent, not a static affordability filter.
    """
    if (type(skus) is not tuple or not 1 <= len(skus) <= MAX_SKUS
            or any(not isinstance(sku, BudgetSKU) for sku in skus)):
        raise ValueError("provide 1–12 BudgetSKU objects as a tuple")
    ids = sorted(sku.sku_id for sku in skus)
    if (not isinstance(catalog, tuple) or
            any(not isinstance(row, tuple) or len(row) != len(ids) for row in catalog)):
        raise ValueError("catalog must contain joint request tuples")
    validated = action_catalog(skus, [dict(zip(ids, row)) for row in catalog])
    representatives: dict[tuple[int, ...], tuple[int, bool]] = {}
    for index, request in enumerate(validated):
        orders = project_action(skus, state, request)
        executed = tuple(orders[sku_id] for sku_id in ids)
        unchanged = executed == request
        previous = representatives.get(executed)
        if previous is None or (unchanged and not previous[1]):
            representatives[executed] = (index, unchanged)
    selected = {index for index, _ in representatives.values()}
    return tuple(index in selected for index in range(len(validated)))


def _seeds(data: object, name: str) -> tuple[int, ...]:
    if not isinstance(data, list) or not 1 <= len(data) <= MAX_EPISODES:
        raise ValueError(f"{name} must contain 1–100 seeds")
    for seed in data:
        bounded(seed, name, 0, MAX_SEED)
    if len(set(data)) != len(data):
        raise ValueError(f"{name} must be unique")
    return tuple(data)


def train_and_evaluate(data: object, output_dir: Path, *, algorithm: str = "ppo",
                       timesteps: int = 1024, agent_seed: int = 42) -> dict:
    """Train on explicit scenario seeds and evaluate on disjoint matched scenarios."""
    if algorithm not in ("dqn", "ppo", "maskable_ppo"):
        raise ValueError("algorithm must be dqn, ppo or maskable_ppo")
    masked = algorithm == "maskable_ppo"
    bounded(timesteps, "timesteps", 128, MAX_TIMESTEPS)
    bounded(agent_seed, "agent_seed", 0, 2**32 - 1)
    data = _object(data, {"skus", "targets", "daily_budget_cents", "episode_budget_cents",
                          "actions", "train_seeds", "eval_seeds"}, "input")
    skus = skus_from_json(data["skus"])
    baseline_policies(skus, data["targets"])
    train_seeds, eval_seeds = _seeds(data["train_seeds"], "train_seeds"), _seeds(data["eval_seeds"], "eval_seeds")
    if set(train_seeds) & set(eval_seeds):
        raise ValueError("training and evaluation scenario seeds must be disjoint")
    catalog = action_catalog(skus, data["actions"])
    budgets = {"daily_budget_cents": data["daily_budget_cents"],
               "episode_budget_cents": data["episode_budget_cents"]}
    # Validate configuration before any optional imports or filesystem writes.
    MultiSKUInventory(skus, **budgets, seed=train_seeds[0])

    import stable_baselines3 as sb3
    import torch
    from .gym_budget_inventory import BudgetInventoryEnv

    if masked:
        from sb3_contrib import MaskablePPO
        cls = MaskablePPO
    else:
        cls = sb3.DQN if algorithm == "dqn" else sb3.PPO

    # Use the same held-out seeds for all policies; do not tune on these results.
    report = compare_baselines(skus, data["targets"], **budgets, seeds=eval_seeds)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    env = BudgetInventoryEnv(skus, catalog, **budgets, scenario_seeds=train_seeds)
    hyper = (dict(buffer_size=2048, learning_starts=32, batch_size=32,
                  train_freq=4, gradient_steps=1, target_update_interval=128)
             if algorithm == "dqn" else dict(n_steps=128, batch_size=32, n_epochs=4))
    try:
        model = cls("MlpPolicy", env, seed=agent_seed, device="cpu", verbose=0,
                    policy_kwargs={"net_arch": [64, 64]}, **hyper)
        if masked:
            model.learn(total_timesteps=timesteps, use_masking=True)
        else:
            model.learn(total_timesteps=timesteps)
        actual_timesteps = model.num_timesteps
        model.save(str(output_dir / "model.zip"))
        # Evaluate the actual persisted checkpoint, on separate environments.
        model = cls.load(str(output_dir / "model.zip"), device="cpu")
        episodes = []
        for seed in eval_seeds:
            evaluation = BudgetInventoryEnv(skus, catalog, **budgets, scenario_seeds=(seed,))
            try:
                obs, _ = evaluation.reset(seed=0)
                items = {sku.sku_id: [] for sku in skus}
                spend = 0
                projected = 0
                done = False
                available_actions = []
                while not done:
                    if masked:
                        mask = evaluation.action_masks()
                        action, _ = model.predict(obs, deterministic=True, action_masks=mask)
                        index = int(action.item())
                        if not 0 <= index < len(mask) or not mask[index]:
                            raise RuntimeError("masked policy selected an unavailable action")
                        available_actions.append(int(mask.sum()))
                    else:
                        action, _ = model.predict(obs, deterministic=True)
                        index = int(action.item())
                    obs, _, done, _, info = evaluation.step(index)
                    for sku_id, row in info["day"].items:
                        items[sku_id].append(row)
                    spend += info["day"].purchase_spend_cents
                    projected += info["projected"]
                episodes.append({"seed": seed, **_totals([row for rows in items.values() for row in rows]),
                                 "per_sku": {key: _totals(rows) for key, rows in sorted(items.items())},
                                 "purchase_spend_cents": spend,
                                 "remaining_episode_budget_cents": evaluation.core.observation().remaining_episode_budget_cents,
                                 "projected_steps": projected})
                if masked:
                    episodes[-1]["available_action_counts"] = available_actions
            finally:
                evaluation.close()
        demand = sum(row["demand"] for row in episodes)
        served = sum(row["served"] for row in episodes)
        learned = {"episodes": episodes, "mean_cost_cents": mean(row["total_cost_cents"] for row in episodes),
                   "mean_purchase_spend_cents": mean(row["purchase_spend_cents"] for row in episodes),
                   "total_demand": demand, "total_served": served, "total_lost": demand - served,
                   "unit_fill_rate": served / demand if demand else None,
                   "mean_paired_cost_delta_vs_no_order_cents": mean(
                       row["total_cost_cents"] - base["total_cost_cents"] for row, base in
                       zip(episodes, report["policies"]["no_order"]["episodes"]))}
        result = {"schema_version": 1, "kind": "budget_inventory_training", "algorithm": algorithm,
                  "scenario_version": 1, "agent_seed": agent_seed, "train_seeds": list(train_seeds), "eval_seeds": list(eval_seeds),
                  "requested_timesteps": timesteps, "actual_timesteps": actual_timesteps,
                  "reward_divisor": 100, "observation_encoding": "dated_bounds_v1",
                  "action_catalog": [list(row) for row in catalog],
                  "sku_order": sorted(sku.sku_id for sku in skus), "input": data,
                  "evaluation": {**report["policies"], algorithm: learned}}
        if masked:
            result["action_masking"] = "canonical_projected_orders_v1"
        (output_dir / "results.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        return result
    finally:
        env.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--algorithm", choices=("dqn", "ppo", "maskable_ppo"), default="ppo")
    parser.add_argument("--timesteps", type=int, default=1024)
    parser.add_argument("--agent-seed", type=int, default=42)
    args = parser.parse_args()
    try:
        with open(args.input, "rb") as file:
            raw = file.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("input exceeds 1 MB")
        result = train_and_evaluate(decode_procurement_json(raw), args.output,
                                    algorithm=args.algorithm, timesteps=args.timesteps,
                                    agent_seed=args.agent_seed)
    except (ValueError, OSError, RecursionError, ImportError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
