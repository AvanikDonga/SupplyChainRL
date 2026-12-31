"""Matched-seed evaluation of simple budget-aware inventory policies."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from fractions import Fraction
from statistics import mean
from typing import Callable

from .inventory import LIMIT, bounded
from .multi_period_inventory import _object
from .multi_sku_inventory import (
    MAX_SKUS, BudgetSKU, MultiSKUInventory, PortfolioState, _totals, skus_from_json,
)
from .procurement import MAX_INPUT_BYTES, decode_procurement_json
from .stochastic_inventory import MAX_SEED

MAX_EPISODES = 100
MAX_WORK = 5_000_000
Policy = Callable[[PortfolioState], dict[str, int]]
NAMES = ("no_order", "order_up_to", "shortage_priority")
BALANCED_NAMES = (*NAMES, "balanced_coverage")
PACED_NAMES = (*BALANCED_NAMES, "paced_coverage")
DEMAND_NAMES = (*PACED_NAMES, "demand_aware")
SERVICE_NAMES = (*DEMAND_NAMES, "service_aware")
ADAPTIVE_NAMES = (*SERVICE_NAMES, "budget_adaptive")


def _balanced_orders(ordered, targets, positions, gaps, remaining):
    """Raise capped relative target coverage in bounded progressive phases.

    Each phase uses a ceiling-rounded threshold and allocates at most one
    extra unit per SKU at the next grid point. At least one active SKU then
    reaches its cap or cannot afford its next unit, so there are at most
    len(ordered) phases even for million-unit gaps.
    """
    result = {sku.sku_id: 0 for sku in ordered}

    def next_cost(sku):
        return sku.config.unit_order + (0 if result[sku.sku_id] else sku.config.fixed_order)

    def spend(orders, active):
        return sum(orders[sku.sku_id] * sku.config.unit_order
                   + (sku.config.fixed_order
                      if orders[sku.sku_id] and not result[sku.sku_id] else 0)
                   for sku in active)

    for _ in ordered:
        active = tuple(sku for sku in ordered
                       if result[sku.sku_id] < gaps[sku.sku_id] and next_cost(sku) <= remaining)
        if not active:
            return result

        def at_threshold(level):
            return {sku.sku_id: min(
                gaps[sku.sku_id] - result[sku.sku_id],
                max(0, (targets[sku.sku_id] * level + LIMIT - 1) // LIMIT
                    - positions[sku.sku_id] - result[sku.sku_id]))
                for sku in active}

        low, high = 0, LIMIT
        while low < high:
            middle = (low + high + 1) // 2
            if spend(at_threshold(middle), active) <= remaining:
                low = middle
            else:
                high = middle - 1
        additions = at_threshold(low)
        remaining -= spend(additions, active)
        for key, units in additions.items():
            result[key] += units
        if low == LIMIT:
            return result  # All active gaps are filled at the full target.

        # The next grid point costs more than the remaining funds. Since
        # target <= LIMIT, each needed increment is exactly one unit.
        # At least one of these units will be unaffordable by the end of
        # this pass. Recompute the common threshold for the remaining SKUs
        # rather than giving one SKU all of the leftover budget.
        next_units = at_threshold(low + 1)
        priority = sorted((sku for sku in active if next_units[sku.sku_id]),
                          key=lambda sku: (
                              Fraction(positions[sku.sku_id] + result[sku.sku_id],
                                       targets[sku.sku_id]),
                              -sku.config.shortage, sku.sku_id))
        for sku in priority:
            cost = next_cost(sku)
            if cost <= remaining:
                result[sku.sku_id] += 1
                remaining -= cost
    return result


@dataclass(frozen=True)
class _ForecastBatch:
    sku: BudgetSKU
    cap: int
    scale: int
    benefit: Callable[[int], int]
    base_served: int
    remaining_demand: int

    def projected_fill(self, units: int) -> Fraction:
        # Both forecast quantities are demand- and lead-weight scaled.
        cost = self.sku.config.shortage
        return Fraction(self.base_served * cost + self.benefit(units),
                        self.remaining_demand * cost)


def _forecast_batches(ordered, states, gaps, remaining, profiles):
    """Build economic order caps and projected service from known distributions.

    Forecast a fluid (mean-demand) no-new-orders trajectory with dated
    receipts. A unit delivered on day d can cover at most the suffix of
    forecast lost units from d onward. Average this capped benefit over
    the known lead-time weights, including zero benefit for late arrivals.
    All monetary comparisons use exact scaled integers.
    """
    candidates = {}
    for sku in ordered:
        key, c = sku.sku_id, sku.config
        if not gaps[key] or not c.shortage or c.fixed_order + c.unit_order > remaining:
            continue
        item = states[key]
        demand, demand_weight, lead_weight = profiles[key]
        if not demand or item.next_day > c.horizon:
            continue
        receipts = {}
        for receipt in item.pending:
            receipts[receipt.due_day] = receipts.get(receipt.due_day, 0) + receipt.units
        stock = item.on_hand * demand_weight
        suffix = [0] * (c.horizon + 2)
        for day in range(item.next_day, c.horizon + 1):
            available = stock + receipts.get(day, 0) * demand_weight
            suffix[day] = max(0, demand - available)
            stock = max(0, available - demand)
        for day in range(c.horizon, item.next_day - 1, -1):
            suffix[day] += suffix[day + 1]
        losses = tuple((suffix[item.next_day + lead], weight)
                       for lead, weight in sku.lead_time.outcomes
                       if item.next_day + lead <= c.horizon)
        scale = demand_weight * lead_weight

        def benefit(units, losses=losses, weight=demand_weight, shortage=c.shortage):
            return shortage * sum(w * min(units * weight, loss) for loss, w in losses)

        # The marginal gross benefit is nonincreasing in quantity. Find
        # the largest strictly positive marginal net-benefit quantity
        # before the one-time fee. No iteration over units is necessary.
        low, high = 0, gaps[key]
        while low < high:
            mid = (low + high + 1) // 2
            if benefit(mid) - benefit(mid - 1) > c.unit_order * scale:
                low = mid
            else:
                high = mid - 1
        if low and benefit(low) > (c.fixed_order + low * c.unit_order) * scale:
            total_demand = demand * (c.horizon - item.next_day + 1)
            candidates[key] = _ForecastBatch(
                sku, low, scale, benefit,
                (total_demand - suffix[item.next_day]) * lead_weight,
                total_demand * lead_weight)
    return candidates


def _demand_aware_orders(ordered, states, gaps, remaining, profiles):
    """Greedily allocate affordable batches by forecast net shortage savings."""
    result = {sku.sku_id: 0 for sku in ordered}
    candidates = _forecast_batches(ordered, states, gaps, remaining, profiles)

    # A batch is selected once per SKU. Re-evaluate the affordable
    # quantity and its value after every purchase, since fees can make
    # a previously worthwhile batch unprofitable at a smaller quantity.
    while candidates:
        best = None
        for key, batch in candidates.items():
            c, cap, scale, benefit = (batch.sku.config, batch.cap, batch.scale, batch.benefit)
            if remaining < c.fixed_order:
                continue
            units = min(cap, (remaining - c.fixed_order) // c.unit_order
                        if c.unit_order else cap)
            if not units:
                continue
            cost = c.fixed_order + units * c.unit_order
            net = benefit(units) - cost * scale
            if net <= 0:
                continue
            # Free beneficial orders first, then net value per cent,
            # absolute net value, and lexical SKU ID (iteration order).
            rank = (cost == 0, Fraction(net, scale * cost) if cost else 0,
                    Fraction(net, scale))
            if best is None or rank > best[0]:
                best = (rank, key, units, cost)
        if best is None:
            break
        _, key, units, cost = best
        result[key] = units
        remaining -= cost
        del candidates[key]
    return result


def _service_aware_orders(ordered, states, gaps, remaining, profiles):
    """Share funds across economic batches, then prioritize low forecast fill.

    Service is estimated over the remaining horizon, not measured historic
    fill. Reserve worthwhile batches, share remaining funds, then allocate
    residuals in projected-fill order. Only currently available funds are
    used, and each incremental batch must have positive forecast net value.
    """
    result = {sku.sku_id: 0 for sku in ordered}
    candidates = _forecast_batches(ordered, states, gaps, remaining, profiles)

    def affordable(batch, already, budget):
        c = batch.sku.config
        fee = 0 if already else c.fixed_order
        if budget < fee:
            return 0, 0
        cap = batch.cap - already
        units = min(cap, (budget - fee) // c.unit_order if c.unit_order else cap)
        if not units:
            return 0, 0
        cost = fee + units * c.unit_order
        if batch.benefit(already + units) - batch.benefit(already) <= cost * batch.scale:
            return 0, 0
        return units, cost

    def buy(key, budget):
        nonlocal remaining
        units, cost = affordable(candidates[key], result[key], budget)
        result[key] += units
        remaining -= cost

    # Fully free positive-value orders do not dilute paid funds.
    # For each initially feasible paid SKU, find its smallest profitable
    # batch, including the fee. Net benefit strictly increases up to cap.
    minimums = {}
    for key, batch in candidates.items():
        units, cost = affordable(batch, 0, remaining)
        if units and cost == 0:
            result[key] = units
        elif units:
            c = batch.sku.config
            low, high = 1, units
            while low < high:
                mid = (low + high) // 2
                if batch.benefit(mid) > (c.fixed_order + mid * c.unit_order) * batch.scale:
                    high = mid
                else:
                    low = mid + 1
            # Once the fixed fee is paid, zero-unit-cost orders can
            # take their entire economically useful cap for no extra spend.
            minimums[key] = batch.cap if not c.unit_order else low

    # Reserve one worthwhile batch per SKU if the hard budgets permit,
    # starting with the lowest no-order projected fill. When the total
    # minimum batches are unaffordable, skip any that no longer fit.
    for key in sorted(minimums, key=lambda key: (candidates[key].projected_fill(0), key)):
        batch = candidates[key]
        c = batch.sku.config
        units = minimums[key]
        cost = c.fixed_order + units * c.unit_order
        if cost <= remaining:
            result[key] = units
            remaining -= cost

    # Share remaining funds across purchased SKUs with incremental room.
    # Deficits and affordability are evaluated after the reservation pass.
    paid = [key for key, batch in candidates.items()
            if result[key] and affordable(batch, result[key], remaining)[0]]
    paid.sort(key=lambda key: (candidates[key].projected_fill(result[key]), key))
    for i, key in enumerate(paid):
        buy(key, remaining // (len(paid) - i))

    # Integer division can leave residual funds. Prioritize the lowest
    # projected fill after sharing; no second fee or cap violation.
    paid.sort(key=lambda key: (candidates[key].projected_fill(result[key]), key))
    for key in paid:
        buy(key, remaining)
    return result


def _budget_adaptive_orders(ordered, states, targets, positions, gaps,
                            remaining, episode_remaining, profiles, last_order_days):
    """Select coverage or economic allocation using a remaining-spend proxy."""
    need = 0
    eligible = dict(gaps)
    for sku in ordered:
        key, c = sku.sku_id, sku.config
        item = states[key]
        demand, weight, _ = profiles[key]
        if not demand or item.next_day > last_order_days.get(key, 0):
            eligible[key] = 0
            continue
        # Count only stock and already scheduled receipts within the horizon.
        # This optimistic aggregate proxy ignores their precise arrival dates.
        available = item.on_hand + sum(r.units for r in item.pending if r.due_day <= c.horizon)
        deficit = max(0, demand * (c.horizon - item.next_day + 1) - available * weight)
        units = (deficit + weight - 1) // weight
        if units:
            need += units * c.unit_order + c.fixed_order
    if episode_remaining < need:
        return _balanced_orders(ordered, targets, positions, eligible, remaining)
    return _demand_aware_orders(ordered, states, gaps, remaining, profiles)


def baseline_policies(skus: tuple[BudgetSKU, ...], targets: dict[str, int], *,
                      include_balanced: bool = False,
                      include_paced: bool = False,
                      include_demand: bool = False,
                      include_service: bool = False,
                      include_adaptive: bool = False) -> dict[str, Policy]:
    """Build fixed-target heuristics that observe no future outcomes.

    The order-up-to policy allocates in SKU ID order; shortage priority uses
    descending requested quantity times unit shortage cost, then SKU ID.
    Both greedily buy up to each requested quantity subject to available funds.
    The optional balanced policy first raises relative target coverage jointly.
    Paced coverage adds a horizon-aware spending allowance and excludes orders
    that cannot arrive within the horizon even at the shortest lead time.
    Demand-aware allocation ranks affordable batches by forecast net shortage
    savings per purchasing cent, using known distributions and dated receipts.
    Service-aware allocation shares funds across economic batches and gives
    priority to lower projected remaining-horizon SKU fill.
    Budget-adaptive allocation selects balanced coverage under forecast
    episode purchasing scarcity and demand-aware allocation otherwise.
    """
    if type(include_balanced) is not bool:
        raise ValueError("include_balanced must be a boolean")
    if type(include_paced) is not bool:
        raise ValueError("include_paced must be a boolean")
    if type(include_demand) is not bool:
        raise ValueError("include_demand must be a boolean")
    if type(include_service) is not bool:
        raise ValueError("include_service must be a boolean")
    if type(include_adaptive) is not bool:
        raise ValueError("include_adaptive must be a boolean")
    if type(skus) is not tuple or not 1 <= len(skus) <= MAX_SKUS:
        raise ValueError("provide 1–12 SKUs as a tuple")
    if any(not isinstance(sku, BudgetSKU) for sku in skus):
        raise ValueError("all entries must be BudgetSKU objects")
    ids = {sku.sku_id for sku in skus}
    if len(ids) != len(skus):
        raise ValueError("SKU identifiers must be unique")
    targets = _object(targets, ids, "targets").copy()
    for target in targets.values():
        bounded(target, "target")
    ordered = tuple(sorted(skus, key=lambda sku: sku.sku_id))

    # Use only known lead-time support, never the sampled future lead time.
    last_order_days = {
        sku.sku_id: sku.config.horizon - min(value for value, _ in sku.lead_time.outcomes)
        for sku in ordered if targets[sku.sku_id] and sku.config.max_order
    }

    profiles = {
        sku.sku_id: (sum(value * weight for value, weight in sku.demand.outcomes),
                     sum(weight for _, weight in sku.demand.outcomes),
                     sum(weight for _, weight in sku.lead_time.outcomes))
        for sku in ordered
    } if include_demand or include_service or include_adaptive else {}

    def allocate(state: PortfolioState, mode: str) -> dict[str, int]:
        if not isinstance(state, PortfolioState):
            raise ValueError("state must be a PortfolioState")
        states = dict(state.items)
        if set(states) != ids:
            raise ValueError("state SKU identifiers do not match the policy")
        result = {sku.sku_id: 0 for sku in ordered}
        if mode == "no_order":
            return result
        gaps, positions = {}, {}
        for sku in ordered:
            item = states[sku.sku_id]
            position = item.on_hand + sum(receipt.units for receipt in item.pending)
            positions[sku.sku_id] = position
            gaps[sku.sku_id] = min(sku.config.max_order, max(0, targets[sku.sku_id] - position),
                                   max(0, LIMIT - position))
        priority = ordered
        if mode == "shortage_priority":
            priority = sorted(ordered, key=lambda sku: (
                -gaps[sku.sku_id] * sku.config.shortage, sku.sku_id))
        remaining = min(state.daily_budget_cents, state.remaining_episode_budget_cents)
        if mode == "budget_adaptive":
            return _budget_adaptive_orders(ordered, states, targets, positions, gaps, remaining,
                                           state.remaining_episode_budget_cents, profiles, last_order_days)
        if mode == "service_aware":
            return _service_aware_orders(ordered, states, gaps, remaining, profiles)
        if mode == "demand_aware":
            return _demand_aware_orders(ordered, states, gaps, remaining, profiles)
        if mode == "paced_coverage":
            for key in gaps:
                if state.next_day > last_order_days.get(key, 0):
                    gaps[key] = 0
            # A covered or hard-budget-unaffordable SKU cannot set today's
            # pacing window. Use the earliest useful deadline among gaps.
            actionable = tuple(sku for sku in ordered if gaps[sku.sku_id]
                               and sku.config.unit_order + sku.config.fixed_order <= remaining)
            if not actionable:
                return result
            order_days_left = min(last_order_days[sku.sku_id] for sku in actionable) - state.next_day + 1
            # Unspent episode funds are included in tomorrow's allowance.
            allowance = (state.remaining_episode_budget_cents + order_days_left - 1) // order_days_left
            remaining = min(remaining, allowance)
            urgent = tuple(sku for sku in actionable if last_order_days[sku.sku_id] == state.next_day)
            later = tuple(sku for sku in actionable if last_order_days[sku.sku_id] > state.next_day)
            # Give last-chance orders first access to today's allowance,
            # then balance later gaps with funds left. These disjoint groups
            # together require no more progressive work than the full set.
            for group in (urgent, later):
                additions = _balanced_orders(group, targets, positions, gaps, remaining)
                result.update(additions)
                remaining -= sum(additions[sku.sku_id] * sku.config.unit_order
                                 + (sku.config.fixed_order if additions[sku.sku_id] else 0)
                                 for sku in group)
            return result
        if mode == "balanced_coverage":
            return _balanced_orders(ordered, targets, positions, gaps, remaining)
        for sku in priority:
            c = sku.config
            if not gaps[sku.sku_id] or remaining < c.fixed_order:
                continue
            affordable = ((remaining - c.fixed_order) // c.unit_order
                          if c.unit_order else gaps[sku.sku_id])
            units = min(gaps[sku.sku_id], affordable)
            if units:
                result[sku.sku_id] = units
                remaining -= units * c.unit_order + c.fixed_order
        return result

    names = (ADAPTIVE_NAMES if include_adaptive else SERVICE_NAMES if include_service
             else DEMAND_NAMES if include_demand else PACED_NAMES if include_paced
             else BALANCED_NAMES if include_balanced else NAMES)
    return {name: (lambda obs, mode=name: allocate(obs, mode)) for name in names}


def sku_service_metrics(episodes: list[dict], sku_ids: tuple[str, ...]) -> dict:
    """Demand-weighted rate within each SKU, with equal-weight SKU summaries."""
    rates = {}
    for key in sku_ids:
        demand = sum(row["per_sku"][key]["demand"] for row in episodes)
        served = sum(row["per_sku"][key]["served"] for row in episodes)
        rates[key] = served / demand if demand else None
    defined = [rate for rate in rates.values() if rate is not None]
    return {
        "per_sku_fill_rates": rates,
        "minimum_sku_fill_rate": min(defined) if defined else None,
        "macro_sku_fill_rate": mean(defined) if defined else None,
        "sku_fill_rate_gap": max(defined) - min(defined) if defined else None,
    }


def _comparison_work(skus: tuple[BudgetSKU, ...], episodes: int, policy_count: int, *,
                     include_balanced: bool = False, include_paced: bool = False,
                     include_demand: bool = False, include_service: bool = False,
                     include_adaptive: bool = False) -> int:
    """Shared estimate for validated benchmark inputs, before simulation."""
    horizon = skus[0].config.horizon
    work = episodes * horizon * policy_count * sum(
        len(sku.demand.outcomes) + len(sku.lead_time.outcomes) + horizon + len(sku.config.initial_receipts) for sku in skus)
    if include_balanced or include_paced or include_demand or include_service or include_adaptive:
        # Each progressive phase removes at least one active SKU. Account
        # for the worst-case number of threshold evaluations and cost sums.
        work += (2 if include_paced or include_demand or include_service or include_adaptive else 1) * episodes * horizon * len(skus)**2 * (2 * LIMIT.bit_length() + 8)
    if include_demand or include_service or include_adaptive:
        # Fluid forward/backward projection, lead-weight benefit calls
        # during binary search and at most one allocation pass per SKU.
        work += episodes * horizon * sum(
            2 * horizon + len(sku.config.initial_receipts) + horizon
            + len(sku.demand.outcomes)
            + len(sku.lead_time.outcomes) * (2 * LIMIT.bit_length() + len(skus) + 3)
            for sku in skus)
    if include_service or include_adaptive:
        # A separate fluid projection, marginal and minimum-batch
        # searches, three sorting passes and bounded affordability checks.
        work += episodes * horizon * sum(
            3 * horizon + len(sku.config.initial_receipts) + len(sku.demand.outcomes)
            + len(sku.lead_time.outcomes) * (3 * LIMIT.bit_length() + 18 + len(skus))
            for sku in skus)
    if include_adaptive:
        # Aggregate receipt scan plus the more expensive of two mutually
        # exclusive allocation branches. Pending receipts grow at most one per day.
        demand_work = sum(3 * horizon + len(sku.config.initial_receipts)
                          + len(sku.demand.outcomes)
                          + len(sku.lead_time.outcomes) * (2 * LIMIT.bit_length() + len(skus) + 3)
                          for sku in skus)
        coverage_work = len(skus)**2 * (2 * LIMIT.bit_length() + 8)
        pressure_work = sum(horizon + len(sku.config.initial_receipts) + 8 for sku in skus)
        work += episodes * horizon * (pressure_work + max(demand_work, coverage_work))
    return work


def compare_baselines(skus: tuple[BudgetSKU, ...], targets: dict[str, int], *,
                      daily_budget_cents: int, episode_budget_cents: int,
                      seeds: tuple[int, ...], include_balanced: bool = False,
                      include_paced: bool = False,
                      include_demand: bool = False,
                      include_service: bool = False,
              include_adaptive: bool = False) -> dict:
    """Evaluate fixed policies against the same independent seed set."""
    policies = baseline_policies(skus, targets, include_balanced=include_balanced,
                                 include_paced=include_paced, include_demand=include_demand,
                                 include_service=include_service, include_adaptive=include_adaptive)
    if type(seeds) is not tuple or not 1 <= len(seeds) <= MAX_EPISODES:
        raise ValueError("provide 1–100 evaluation seeds as a tuple")
    for seed in seeds:
        bounded(seed, "seed", 0, MAX_SEED)
    if len(set(seeds)) != len(seeds):
        raise ValueError("evaluation seeds must be unique")
    if len({sku.config.horizon for sku in skus}) != 1:
        raise ValueError("all SKUs must share a horizon")
    work = _comparison_work(skus, len(seeds), len(policies), include_balanced=include_balanced,
                            include_paced=include_paced, include_demand=include_demand,
                            include_service=include_service, include_adaptive=include_adaptive)
    if work > MAX_WORK:
        raise ValueError("comparison exceeds simulation-work budget")
    results = {}
    for name, policy in policies.items():
        episodes = []
        for seed in seeds:
            env = MultiSKUInventory(skus, daily_budget_cents=daily_budget_cents,
                                    episode_budget_cents=episode_budget_cents, seed=seed)
            days = []
            while not env.done:
                days.append(env.step(policy(env.observation())))
            total = _totals([row for day in days for _, row in day.items])
            per_sku = {sku.sku_id: _totals([dict(day.items)[sku.sku_id] for day in days])
                       for sku in sorted(skus, key=lambda sku: sku.sku_id)}
            episodes.append({
                "seed": seed, **total,
                "purchase_spend_cents": sum(day.purchase_spend_cents for day in days),
                "remaining_episode_budget_cents": env.observation().remaining_episode_budget_cents,
                "per_sku": per_sku,
            })
        demand = sum(row["demand"] for row in episodes)
        served = sum(row["served"] for row in episodes)
        results[name] = {
            "episodes": episodes,
            "mean_cost_cents": mean(row["total_cost_cents"] for row in episodes),
            "mean_purchase_spend_cents": mean(row["purchase_spend_cents"] for row in episodes),
            "total_demand": demand, "total_served": served,
            "total_lost": demand - served,
            "unit_fill_rate": served / demand if demand else None,
        }
        if include_balanced or include_paced or include_demand or include_service or include_adaptive:
            results[name].update(sku_service_metrics(episodes, tuple(sorted(targets))))
    reference = results["no_order"]["episodes"]
    for name, result in results.items():
        result["mean_paired_cost_delta_vs_no_order_cents"] = mean(
            row["total_cost_cents"] - base["total_cost_cents"]
            for row, base in zip(result["episodes"], reference))
    return {
        "schema_version": (6 if include_adaptive else 5 if include_service else 4 if include_demand
                           else 3 if include_paced else 2 if include_balanced else 1),
        "kind": "budget_policy_comparison", "scenario_version": 1,
        "seeds": list(seeds), "targets": dict(sorted(targets.items())),
        "daily_budget_cents": daily_budget_cents, "episode_budget_cents": episode_budget_cents,
        "policies": results,
    }


def from_json(data: object, *, include_balanced: bool = False,
              include_paced: bool = False, include_demand: bool = False,
              include_service: bool = False,
              include_adaptive: bool = False) -> dict:
    data = _object(data, {"skus", "targets", "daily_budget_cents",
                          "episode_budget_cents", "seeds"}, "input")
    seeds = data["seeds"]
    if not isinstance(seeds, list) or not 1 <= len(seeds) <= MAX_EPISODES:
        raise ValueError("seeds must be a list of 1–100 entries")
    return compare_baselines(skus_from_json(data["skus"]), data["targets"],
                             daily_budget_cents=data["daily_budget_cents"],
                             episode_budget_cents=data["episode_budget_cents"], seeds=tuple(seeds),
                             include_balanced=include_balanced, include_paced=include_paced,
                             include_demand=include_demand, include_service=include_service, include_adaptive=include_adaptive)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSON policy comparison file")
    parser.add_argument("--include-balanced", action="store_true",
                        help="Compare balanced coverage and include SKU metrics (schema v2).")
    parser.add_argument("--include-paced", action="store_true",
                        help="Compare all five classical policies including paced coverage (schema v3).")
    parser.add_argument("--include-demand", action="store_true",
                        help="Compare six classical policies including demand-aware allocation (schema v4).")
    parser.add_argument("--include-service", action="store_true",
                        help="Compare seven classical policies including service-aware allocation (schema v5).")
    parser.add_argument("--include-adaptive", action="store_true",
                        help="Compare eight classical policies including budget-adaptive allocation (schema v6).")
    args = parser.parse_args()
    try:
        with open(args.input, "rb") as file:
            raw = file.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("input exceeds 1 MB")
        report = from_json(decode_procurement_json(raw), include_balanced=args.include_balanced,
                           include_paced=args.include_paced, include_demand=args.include_demand,
                           include_service=args.include_service, include_adaptive=args.include_adaptive)
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
