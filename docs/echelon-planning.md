# Two-echelon inventory planning

A central depot purchases a single SKU from an upstream supplier and
replenishes downstream retailers. Unlike independent warehouse target
optimization, retailer orders now compete for the same depot stock over time.
The planner searches a finite grid of central depot inventory-position
targets while downstream targets remain fixed.

## Quickstart

```bash
python -m src.echelon_planning --demo
python -m src.echelon_planning --input echelon.json
# Installed wheel: sc-echelon --demo
```

Example JSON:

```json
{
  "depot": {"initial_stock": 20, "lead_time": 2, "max_order": 30,
            "holding_cents": 1, "purchase_cents": 8, "shipment_cents": 2},
  "retailers": [
    {"retailer_id": "North", "initial_stock": 10, "target": 20, "max_demand": 8,
     "lead_time": 2, "holding_cents": 3, "shortage_cents": 80, "service_target": 0.8},
    {"retailer_id": "South", "initial_stock": 8, "target": 16, "max_demand": 6,
     "lead_time": 1, "holding_cents": 3, "shortage_cents": 90, "service_target": 0.8}
  ],
  "targets": [0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60],
  "horizon": 30,
  "episodes": 40,
  "tuning_seed": 1400000,
  "test_seed": 1500000
}
```

All stock quantities, target quantities and costs (integer cents per unit)
are nonnegative integers. Lead times are 1–30 periods. Retailer IDs must be
unique and use ASCII letters, digits, underscores or hyphens. The service
target defaults to 0.8. The planner accepts 1–10 retailers, up to 100 distinct
central targets, horizons of 1–365 periods, 2–1,000 episodes, at most 10,000
units per stock/target/order/demand input, and a bounded simulation workload.
JSON files are limited to 1 MB.

## Event order and evaluation

1. Receive the supplier shipment and the retailer shipments due this period.
2. Draw independent uniform whole-unit retailer demands, serve available
   stock and charge penalties for unmet demand (lost sales).
3. Retailers request enough to restore their inventory position (on-hand plus
   scheduled shipments) to their target. The depot allocates available stock
   proportionally, breaking integer remainder ties by sorted retailer ID.
   Unfilled replenishment requests are not backlogged; next period's policy
   recalculates them from actual inventory positions.
4. Dispatch shipments with retailer-specific lead times. The depot purchases
   enough to restore its own local inventory position to its candidate
   target, subject to the per-period order limit.
5. Charge end-period on-hand holding costs, dispatch and purchase costs.

All central candidates use identical tuning seed blocks. Select the
lowest total tuning cost among candidates meeting every retailer's aggregate
fill-rate floor; ties favor lower central targets. Undefined fill rates
(zero demand) are ineligible. Evaluate only the selected candidate on
disjoint held-out seeds; no reselection follows that test. If no candidate
is feasible, both selected and held-out fields are null.

The synthetic demo selects a central target of 15 units, with held-out mean
episode cost of 4,145.775 cents. Held-out North fill rate is 96.76%, and South
99.52%, above their 80% floors. This is simulated performance, not a field
measurement or guarantee.

## Limits

This is a two-tier distribution model, not arbitrary multi-echelon network
optimization. The upstream supplier fulfills purchases in full after a fixed
lead time; there are no correlated shocks, returns, transfers between
retailers, shared multi-SKU capacity, fixed transport charges, demand
forecasting or backorders. Costs include orders placed and shipments
dispatched before the horizon ends, even if their arrival falls afterward.
There is no salvage/terminal inventory credit or warm-up period. The optimal
target is only the best feasible candidate under the specified tuning sample,
fixed retailer targets and finite-horizon cost model.
