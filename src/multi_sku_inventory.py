"""Synchronized stochastic SKU inventory with shared purchasing budget limits."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json

from .inventory import bounded
from .multi_period_inventory import (
    MAX_LEAD_TIME, DayResult, ScheduleConfig, State, _object, config_from_json, validate_order,
)
from .procurement import MAX_INPUT_BYTES, _identifier, decode_procurement_json
from .stochastic_inventory import MAX_SEED, Distribution, StochasticInventory, _distribution

# At 12 SKUs and 366 days the existing per-SKU quantity/cost limits keep
# aggregate integer costs within the JSON safe-integer range.
MAX_SKUS = 12
MAX_BUDGET = 2**53 - 1


@dataclass(frozen=True)
class BudgetSKU:
    sku_id: str
    config: ScheduleConfig
    demand: Distribution
    lead_time: Distribution

    def __post_init__(self):
        _identifier(self.sku_id, "sku_id")
        if not isinstance(self.config, ScheduleConfig):
            raise ValueError("config must be a ScheduleConfig")
        if not isinstance(self.demand, Distribution) or not isinstance(self.lead_time, Distribution):
            raise ValueError("demand and lead_time must be Distribution objects")
        for value, _ in self.lead_time.outcomes:
            bounded(value, "lead time outcome", 1, MAX_LEAD_TIME)


@dataclass(frozen=True)
class PortfolioState:
    next_day: int
    daily_budget_cents: int
    remaining_episode_budget_cents: int
    items: tuple[tuple[str, State], ...]


@dataclass(frozen=True)
class PortfolioDay:
    day: int
    purchase_spend_cents: int  # Includes fixed order fees.
    unused_daily_budget_cents: int
    remaining_episode_budget_cents: int
    items: tuple[tuple[str, DayResult], ...]


def _sku_seed(seed: int, sku_id: str) -> int:
    digest = hashlib.sha256(f"multi-sku-v1:{seed}:{sku_id}".encode("ascii")).digest()
    return int.from_bytes(digest, "big") & MAX_SEED


class MultiSKUInventory:
    """Validate the complete joint action before advancing any SKU.

    Budget is charged when an order is placed; unused daily limits do not
    roll over, and episode budget persists. Operating costs do not consume
    the purchasing budget.
    """
    def __init__(self, skus: tuple[BudgetSKU, ...], *, daily_budget_cents: int,
                 episode_budget_cents: int, seed: int):
        if type(skus) is not tuple or not 1 <= len(skus) <= MAX_SKUS:
            raise ValueError("provide 1–12 SKUs as a tuple")
        if any(not isinstance(sku, BudgetSKU) for sku in skus):
            raise ValueError("all entries must be BudgetSKU objects")
        if len({sku.sku_id for sku in skus}) != len(skus):
            raise ValueError("SKU identifiers must be unique")
        if len({sku.config.horizon for sku in skus}) != 1:
            raise ValueError("all SKUs must share a horizon")
        bounded(daily_budget_cents, "daily_budget_cents", 0, MAX_BUDGET)
        bounded(episode_budget_cents, "episode_budget_cents", 0, MAX_BUDGET)
        bounded(seed, "seed", 0, MAX_SEED)
        self._skus = tuple(sorted(skus, key=lambda sku: sku.sku_id))
        self._daily_budget = daily_budget_cents
        self._episode_budget = episode_budget_cents
        self._seed = seed
        self.reset()

    def reset(self, seed: int | None = None) -> PortfolioState:
        resolved = self._seed if seed is None else seed
        bounded(resolved, "seed", 0, MAX_SEED)
        engines = {
            sku.sku_id: StochasticInventory(sku.config, sku.demand, sku.lead_time,
                                            seed=_sku_seed(resolved, sku.sku_id))
            for sku in self._skus
        }
        self._engines, self._seed = engines, resolved
        self._remaining = self._episode_budget
        return self.observation()

    def observation(self) -> PortfolioState:
        items = tuple((key, env.observation()) for key, env in self._engines.items())
        return PortfolioState(items[0][1].next_day, self._daily_budget, self._remaining, items)

    @property
    def done(self) -> bool:
        return self.observation().next_day > self._skus[0].config.horizon

    def step(self, orders: dict[str, int]) -> PortfolioDay:
        if self.done:
            raise RuntimeError("episode finished; reset before stepping again")
        orders = _object(orders, set(self._engines), "orders")
        state = self.observation()
        states = dict(state.items)
        spend = 0
        # All validation is independent of the sampled outcomes.
        for sku in self._skus:
            units = orders[sku.sku_id]
            validate_order(sku.config, states[sku.sku_id], units)
            spend += units * sku.config.unit_order + (sku.config.fixed_order if units else 0)
        if spend > min(self._daily_budget, self._remaining):
            raise ValueError("joint order exceeds shared purchasing budget")
        items = tuple((key, env.step(orders[key])) for key, env in self._engines.items())
        self._remaining -= spend
        return PortfolioDay(state.next_day, spend, self._daily_budget - spend,
                            self._remaining, items)


def _totals(rows: list[DayResult]) -> dict:
    totals = {key: sum(getattr(row, key) for row in rows) for key in (
        "received", "ordered", "demand", "served", "lost", "holding_cost_cents",
        "shortage_cost_cents", "purchase_cost_cents", "fixed_order_cost_cents", "total_cost_cents")}
    return {**totals, "fill_rate": totals["served"] / totals["demand"] if totals["demand"] else None}


def skus_from_json(entries: object) -> tuple[BudgetSKU, ...]:
    """Parse SKU configuration and weighted distributions shared by replay and evaluation."""
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_SKUS:
        raise ValueError("skus must be a list of 1–12 entries")
    skus = []
    for entry in entries:
        entry = _object(entry, {"sku_id", "config", "demand", "lead_time"}, "SKU")
        skus.append(BudgetSKU(entry["sku_id"], config_from_json(entry["config"]),
                              _distribution(entry["demand"], "demand"),
                              _distribution(entry["lead_time"], "lead_time")))
    return tuple(skus)


def simulate_multi_sku(data: object) -> dict:
    """Replay a fixed daily joint order vector under both budget limits."""
    data = _object(data, {"skus", "seed", "daily_budget_cents",
                          "episode_budget_cents", "orders"}, "input")
    skus = skus_from_json(data["skus"])
    env = MultiSKUInventory(skus, daily_budget_cents=data["daily_budget_cents"],
                            episode_budget_cents=data["episode_budget_cents"], seed=data["seed"])
    orders = data["orders"]
    if not isinstance(orders, list) or len(orders) != skus[0].config.horizon:
        raise ValueError("orders length must equal horizon")
    results = [env.step(row) for row in orders]
    states = dict(env.observation().items)
    per_sku = {}
    for sku in sorted(skus, key=lambda item: item.sku_id):
        rows = [dict(day.items)[sku.sku_id] for day in results]
        state = states[sku.sku_id]
        per_sku[sku.sku_id] = {
            **_totals(rows), "initial_stock": sku.config.initial_stock,
            "initial_pending_units": sum(r.units for r in sku.config.initial_receipts),
            "terminal_stock": state.on_hand,
            "terminal_pending_units": sum(r.units for r in state.pending),
            "terminal_receipts": [asdict(r) for r in state.pending],
        }
    return {
        "schema_version": 1, "kind": "multi_sku_inventory_schedule", "scenario_version": 1,
        "seed": data["seed"], "daily_budget_cents": data["daily_budget_cents"],
        "episode_budget_cents": data["episode_budget_cents"],
        "days": [{"day": day.day, "purchase_spend_cents": day.purchase_spend_cents,
                  "unused_daily_budget_cents": day.unused_daily_budget_cents,
                  "remaining_episode_budget_cents": day.remaining_episode_budget_cents,
                  "items": {key: asdict(row) for key, row in day.items}} for day in results],
        "summary": {**_totals([row for day in results for _, row in day.items]),
                    "purchase_spend_cents": sum(day.purchase_spend_cents for day in results),
                    "remaining_episode_budget_cents": env.observation().remaining_episode_budget_cents},
        "per_sku": per_sku,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSON multi-SKU schedule file")
    args = parser.parse_args()
    try:
        with open(args.input, "rb") as file:
            raw = file.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("input exceeds 1 MB")
        report = simulate_multi_sku(decode_procurement_json(raw))
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
