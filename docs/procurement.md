# Multi-supplier procurement allocation (development preview)

This deterministic, single-SKU planning model allocates a known net
requirement among suppliers for one delivery deadline. It is not an
executed purchase order, a supplier reliability model or a multiday
inventory simulation.

```bash
python -m src.procurement --demo
python -m src.procurement --input examples/procurement.json
```

After installing the development package, use `sc-procurement` with the same
arguments. The synthetic example requires 100 units within five days.

| Supplier | Capacity | Unit cost (cents) | Fixed fee (cents) | Lead time (days) |
| --- | ---: | ---: | ---: | ---: |
| North | 60 | 7 | 20 | 3 |
| South | 50 | 9 | 0 | 5 |
| Overseas | 100 | 2 | 0 | 7 |

North supplies 60 units and South supplies 40. Overseas is cheaper per
unit but ineligible because its deterministic lead time exceeds the
deadline. Total modeled purchase cost is 800 cents (including the fixed
fee); none of the requirement is unmet. The no-purchase penalty is
2,000 cents. These are illustrative synthetic costs, not business savings.

## Inputs and objective

The JSON requires `sku_id`, `required_units`, `deadline_days`,
`shortage_cost_cents` (per unmet unit) and a list of `suppliers` with
the five fields shown in the example. JSON files with duplicate object keys
(including within supplier entries) are rejected. Every supplier ID must be unique.
IDs are 1–64 ASCII letters, digits, periods, underscores or hyphens,
starting with an alphanumeric character. Quantities are integers from
0 to 2,000, lead times and deadlines are 0–365 calendar days, and costs
are integer cents from 0 to 1,000,000. At most 12 suppliers and five
million candidate transitions are supported; oversized searches are rejected.

For each supplier, choose a nonnegative whole-unit order no greater than
its capacity (zero if late). Total orders cannot exceed the net
requirement. Minimize variable purchasing cost, plus a fixed fee for each
nonzero order, plus the per-unit penalty for unmet demand. The dynamic
program considers every permitted quantity for each supplier and stores the
least purchasing cost for each exact total; reconstruction yields an
optimal allocation for the bounded model. Objective ties favor fewer
unmet units; for ties at the same total, backtracking prefers smaller
orders from later supplier IDs in sorted order. Price and deadline alone
may not satisfy the full requirement: infeasible capacity or sufficiently
high purchasing costs can leave unmet units. Zero requirement costs zero.

The model assumes all on-time orders arrive in full, simultaneous order
placement, a single deadline and consistent currency and unit of measure.
It does not use forecast output automatically, model minimum order sizes,
volume discounts, uncertain lead times, reliability, shared budgets or
capacity across multiple SKUs. Compute the net requirement separately
from available stock and authorized demand. Use synthetic or authorized
data locally; do not commit client quotes or procurement datasets.
