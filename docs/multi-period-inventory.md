# Deterministic multi-period inventory (development preview)

The daily schedule simulator extends the single-SKU lost-sales inventory model
with explicit initial commitments and order-specific delivery dates. It is a
deterministic replay tool, not a forecast or an optimizer.

## Run a synthetic example

```bash
python -m src.multi_period_inventory --input examples/multi-period-inventory.json
# After installing the development package:
sc-inventory-schedule --input examples/multi-period-inventory.json
```

The five-day example serves 16 of 20 units (80% fill rate), loses four units,
receives 12 units and ends with zero on-hand and five units due on day 7.
Total synthetic cost is 139 cents: 22 holding, 60 shortage, 48 purchase and
9 fixed order fees. These are illustrative accounting figures, not measured
operational savings.

## Input contract

The input JSON contains exactly `config` and `schedule`. The configuration
requires `horizon` (1–366 days), `initial_stock`, `max_order`, `holding`,
`shortage`, `unit_order`, `fixed_order` and `initial_receipts`. The receipt list
may be empty or contain up to 366 objects with positive integer `due_day` and
`units`. Initial due days range from 1 through horizon + 365. Multiple receipts
on the same day are summed. Costs are nonnegative integer cents; holding and
shortage are per unit per day, purchase is per ordered unit, and the fixed fee
applies once per positive order.

The schedule contains exactly one row per day, in chronological order, with
integer `order_units` (0 through max_order), `lead_time` (1–365, including when
ordering zero), and nonnegative `demand`. Individual quantities and cost rates
are bounded at 1,000,000. The inventory position (on-hand plus all pending
units plus the new order) must not exceed that bound **before settlement**.
The CLI accepts JSON files up to 1,000,000 bytes and rejects duplicate keys.

## Timing and accounting

1. The decision is selected using the previous closing state, including known
   pending commitments, before observing today's demand.
2. Today’s due receipts arrive in full. An order placed on day t is scheduled
   for day t + lead_time; no same-day new-order arrivals.
3. Demand is served from stock; unserved demand is lost, not backordered.
4. Holding is charged on closing stock and shortage on lost units; purchase
   and fixed fees are charged on order placement, even for post-horizon
   arrivals. Acquisition cost of initial commitments is excluded as sunk.

The report contains per-day receipts, orders, demand, service, closing inventory,
pending units and cost components, plus aggregate totals and dated terminal
receipts. Fill rate is null if there is no demand. There is no terminal salvage
value or penalty beyond the recorded daily costs.

For online policy experiments, instantiate `MultiPeriodInventory(ScheduleConfig(...))`,
choose an order using `observation()`, then call
`step(order_units, lead_time=..., demand=...)` with externally supplied outcomes.
The immutable state does not contain future demand. `done` marks the completed
horizon and `reset()` restores initial commitments. This preview is single-SKU,
full-fill, deterministic, with one order per day. For stochastic demand and
lead-time outcomes, see the [seeded scenario wrapper](stochastic-inventory.md).
Shared multi-SKU constraints, adaptive policies and dashboard integration remain
future work. It does not alter the existing Gymnasium environment.
