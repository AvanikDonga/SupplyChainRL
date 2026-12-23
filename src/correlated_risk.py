"""Paired synthetic portfolio stress evaluation with common supplier signals."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import random
from statistics import mean

from .inventory import Config, Inventory, bounded
from .policy_eval import order_up_to
from .portfolio_optimization import MAX_SKUS, MAX_WORK, SKU
from .risk_analysis import summarize_risk

MAX_SEED = 2**63 - 1


@dataclass(frozen=True)
class FixedSKU:
    sku_id: str
    config: Config
    target: int
    service_target: float = 0.9

    def __post_init__(self):
        # Reuse the portfolio identifier, target, configuration and floor contract.
        SKU(self.sku_id, self.config, (self.target,), self.service_target)


def _fraction(value: float, name: str) -> None:
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise ValueError(f"{name} must be finite and in [0, 1]")


def _stream(seed: int, label: str) -> random.Random:
    # Stable named streams: never use Python's process-randomized hash().
    key = hashlib.sha256(f"portfolio-risk-v1:{seed}:{label}".encode("ascii")).digest()
    return random.Random(int.from_bytes(key, "big"))


def _empty(seed: int) -> dict:
    return dict(seed=seed, cost_cents=0, demand=0, served=0, lost=0, ordered=0)


def _add(row: dict, info: dict, action: int) -> None:
    row["cost_cents"] += info["total_cost"]
    for field in ("demand", "served", "lost"):
        row[field] += info[field]
    row["ordered"] += action


def _joint_service(rows: list[list[dict]], skus: list[FixedSKU]) -> dict:
    # A joint comparison requires a defined episode fill rate for every SKU.
    misses = [sum(row["served"] / row["demand"] < sku.service_target
                  for row, sku in zip(episode, skus))
              for episode in rows if all(row["demand"] for row in episode)]
    return {
        "eligible_episodes": len(misses),
        "any_sku_below_floor_probability": sum(n >= 1 for n in misses) / len(misses) if misses else None,
        "multiple_skus_below_floor_probability": sum(n >= 2 for n in misses) / len(misses) if misses else None,
    }


def compare_supplier_risk(
    skus: list[FixedSKU], *, coupling: float = 0.75, episodes: int = 200,
    seed: int = 800_000, portfolio_service_target: float = 0.9,
) -> dict:
    """Compare fixed targets under independent vs coupled arrival signals.

    On each period the alternative uses one shared uniform draw for every
    SKU with probability coupling, otherwise the same independent SKU draws
    as the reference. Marginal full-fill probabilities and demand distributions
    are unchanged. The coupling parameter is not a Pearson correlation.
    """
    _fraction(coupling, "coupling")
    _fraction(portfolio_service_target, "portfolio_service_target")
    bounded(episodes, "episodes", 2, 10_000)
    bounded(seed, "seed", 0, MAX_SEED - episodes + 1)
    if not isinstance(skus, (tuple, list)) or not 2 <= len(skus) <= MAX_SKUS:
        raise ValueError("provide 2–20 fixed SKUs")
    if any(not isinstance(sku, FixedSKU) for sku in skus):
        raise ValueError("all entries must be fixed SKUs")
    skus = sorted(skus, key=lambda sku: sku.sku_id)
    if len({sku.sku_id for sku in skus}) != len(skus):
        raise ValueError("SKU identifiers must be unique")
    if len({sku.config.horizon for sku in skus}) != 1:
        raise ValueError("all SKUs must have the same horizon")
    horizon = skus[0].config.horizon
    if 2 * episodes * horizon * sum(sku.config.lead_time for sku in skus) > MAX_WORK:
        raise ValueError("comparison exceeds the simulation-work budget")

    modes = ("independent", "coupled")
    all_rows = {mode: [] for mode in modes}
    totals = {mode: [] for mode in modes}
    full_counts = {mode: [0] * len(skus) for mode in modes}
    multiple_half = dict.fromkeys(modes, 0)
    shared_periods = 0
    policies = [order_up_to(sku.config, sku.target) for sku in skus]
    for episode_seed in range(seed, seed + episodes):
        common = _stream(episode_seed, "common")
        arrivals = [_stream(episode_seed, "arrival:" + sku.sku_id) for sku in skus]
        demands = [_stream(episode_seed, "demand:" + sku.sku_id) for sku in skus]
        envs = {mode: [Inventory(sku.config, 0) for sku in skus] for mode in modes}
        rows = {mode: [_empty(episode_seed) for _ in skus] for mode in modes}
        for _ in range(horizon):
            # Choose each action before exposing this period's exogenous outcomes.
            actions = {mode: [policy(env.observation()) for policy, env in zip(policies, envs[mode])]
                       for mode in modes}
            share = common.random() < coupling
            joint_uniform = common.random()
            shared_periods += share
            uniforms = [rng.random() for rng in arrivals]
            period_demands = [rng.randint(0, sku.config.max_demand) for rng, sku in zip(demands, skus)]
            for mode in modes:
                flags = [(joint_uniform if mode == "coupled" and share else u)
                         < sku.config.supplier_fill_prob for sku, u in zip(skus, uniforms)]
                multiple_half[mode] += sum(not flag for flag in flags) >= 2
                for i, (env, action, flag, demand) in enumerate(
                        zip(envs[mode], actions[mode], flags, period_demands)):
                    _, _, _, info = env.step_with_outcome(action, full=flag, demand=demand)
                    full_counts[mode][i] += flag
                    _add(rows[mode][i], info, action)
        for mode in modes:
            all_rows[mode].append(rows[mode])
            totals[mode].append({field: sum(row[field] for row in rows[mode])
                                 for field in ("cost_cents", "demand", "served", "lost", "ordered")}
                                | {"seed": episode_seed})

    periods = episodes * horizon
    scenarios = {}
    for mode in modes:
        scenarios[mode] = {
            "portfolio_metrics": summarize_risk(totals[mode], portfolio_service_target),
            "joint_service": _joint_service(all_rows[mode], skus),
            "multiple_half_fill_signal_period_fraction": multiple_half[mode] / periods,
            "skus": [{
                "sku_id": sku.sku_id,
                "full_fill_signal_fraction": full_counts[mode][i] / periods,
                "metrics": summarize_risk([episode[i] for episode in all_rows[mode]], sku.service_target),
            } for i, sku in enumerate(skus)],
        }
    deltas = [alt["cost_cents"] - ref["cost_cents"]
              for ref, alt in zip(totals["independent"], totals["coupled"])]
    return {
        "schema_version": 1,
        "scope": "synthetic fixed-target supplier dependence comparison; not a calibrated forecast",
        "seed_start": seed, "episodes": episodes, "horizon": horizon,
        "coupling_probability": coupling, "observed_shared_signal_fraction": shared_periods / periods,
        "portfolio_service_target": portfolio_service_target,
        "skus": [{"sku_id": sku.sku_id, "target": sku.target, "service_target": sku.service_target,
                  "config": asdict(sku.config)} for sku in skus],
        "scenarios": scenarios,
        "paired_cost": {
            "mean_coupled_minus_independent_cents": mean(deltas),
            "coupled_more_expensive_fraction": sum(delta > 0 for delta in deltas) / episodes,
            "matched_episodes": episodes,
        },
    }


def from_json(data: dict) -> dict:
    if (not isinstance(data, dict) or "skus" not in data or
            set(data) - {"skus", "coupling", "episodes", "seed", "portfolio_service_target"}):
        raise ValueError("unknown comparison fields or missing skus")
    if not isinstance(data["skus"], list) or not 2 <= len(data["skus"]) <= MAX_SKUS:
        raise ValueError("provide 2–20 fixed SKUs")
    skus = []
    for row in data["skus"]:
        if (not isinstance(row, dict) or not {"sku_id", "target"} <= set(row)
                or set(row) - {"sku_id", "target", "service_target", "config"}):
            raise ValueError("each SKU requires sku_id and target; only known fields are permitted")
        options = dict(row)
        config = options.pop("config", {})
        if not isinstance(config, dict):
            raise ValueError("config must be an object")
        skus.append(FixedSKU(config=Config(**config), **options))
    return compare_supplier_risk(skus, **{k: v for k, v in data.items() if k != "skus"})


def demo() -> dict:
    return compare_supplier_risk([
        FixedSKU("A", Config(), 15, 0.85),
        FixedSKU("B", Config(max_demand=10, supplier_fill_prob=0.6), 25, 0.85),
        FixedSKU("C", Config(max_demand=5), 10, 0.85),
    ])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true")
    mode.add_argument("--input", type=Path, help="JSON fixed-target comparison specification")
    args = parser.parse_args()
    try:
        if args.demo:
            report = demo()
        else:
            with args.input.open("rb") as file:
                raw = file.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ValueError("input exceeds 1 MB")
            report = from_json(json.loads(raw))
    except (ValueError, TypeError, OSError, RecursionError) as exc:
        parser.error(str(exc) if not isinstance(exc, RecursionError) else "JSON nesting exceeds supported depth")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
