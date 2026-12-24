# Warehouse planning walkthrough

A planner has two warehouses, a shared inventory-position budget, and several
SKUs. This exercise shows how to choose replenishment targets, explore a
separate single-SKU transfer decision, and investigate supplier recovery.
All inputs are fictional. Each step is a distinct model, not an integrated
end-to-end simulation or a recommendation to execute purchases or shipments.

## 1. Allocate replenishment targets

From a source checkout with Python 3.10 or newer (no optional dependencies):

```bash
python -m src.network_optimization --demo > network-report.json
```

The example uses 40 tuning and 40 held-out episodes per location-SKU, an 80%
service floor per item, and weighted planning budgets of 50 for North, 40 for
South and 70 across both. The selected targets and independently evaluated
aggregate fill rates are:

| Site | SKU | Target units | Planning units | Held-out fill rate |
| --- | --- | ---: | ---: | ---: |
| North | A | 20 | 20 | 96.34% |
| North | B | 10 | 20 | 88.69% |
| South | A | 15 | 15 | 93.84% |
| South | C | 15 | 15 | 99.73% |

The network uses all 70 planning units. North uses 40 of 50 and South 30 of
40; all held-out service floors are met in this example. Check `status` before
reading `allocation`: an infeasible report has no allocation to use. A
feasible tuning result does not guarantee performance on new demand.
These weighted budgets constrain target inventory positions, not actual
physical storage occupancy. See [network planning](multi-warehouse-optimization.md).

## 2. Explore a transfer for SKU A

For a separate hypothetical snapshot, assume North has 30 units on hand and
South has 5. Assume no outstanding inbound orders or backorders, so the
selected target positions of 20 and 15 are used here as illustrative on-hand
targets. Only SKU A is considered. One direct lane from North to South can
carry at most 8 units, at 20 cents per unit. The shortage penalty at South is
150 cents per missing unit. Run the supplied fixture:

```bash
python -m src.stock_transfers --input examples/warehouse-transfer.json > transfer-report.json
```

| Site | Before | Target | After | Remaining target shortfall |
| --- | ---: | ---: | ---: | ---: |
| North | 30 | 20 | 22 | 0 |
| South | 5 | 15 | 13 | 2 |

The recommendation ships 8 units from North to South. The lane capacity is
binding and North retains two units above its target.

| Cost component | Cents |
| --- | ---: |
| Baseline shortage penalty | 1500 |
| Shipping cost | 160 |
| Remaining shortage penalty | 300 |
| Total modeled cost after transfer | 460 |
| Modeled reduction | 1040 |

The example manually carries the two targets over; the allocator and transfer
solver do not automatically exchange data. In a real system, inventory
position can differ from on-hand stock. Before adapting this exercise,
reconcile expected receipts, backorders, actual physical capacity, demand,
transport delay and constraints shared by multiple SKUs. The cost reduction
is a difference between synthetic penalty objectives, not realized savings.
See [stock transfers](stock-transfers.md).

## 3. Investigate supplier recovery separately

```bash
python -m src.recovery_optimization --demo > recovery-report.json
```

This independent two-echelon example starts from a depot target of 15, with
normal order capacity restored after a declared six-period outage. It selects
an uplift of 5 units for 2 periods using tuning episodes, then compares the
selected policy to the zero-uplift baseline on matched held-out episodes.

| Held-out metric | Baseline | Selected recovery policy |
| --- | ---: | ---: |
| Overall fill rate | 85.84% | 87.03% |
| Mean lost units | 30.000 | 27.475 |
| Mean episode cost (cents) | 5521.75 | 5451.95 |

This is a distinct synthetic demand and cost model, not the two-warehouse
transfer snapshot. Do not add cost changes across the models. The outage end
is known to the simulator; it does not detect real-time supplier recovery.
See [recovery optimization](recovery-optimization.md).

## Next experiments

- Tighten the shared warehouse budget and inspect whether the tuning allocation
  becomes infeasible or misses a held-out service floor.
- Change the transfer lane limit to 10 or its unit cost to 150 and compare
  the shipment, remaining shortfall, and modeled cost.
- Try a different outage length while keeping recovery candidates within the
  remaining horizon, then compare held-out outcomes without reselecting on them.

Use the installed equivalents `sc-network`, `sc-transfers` and `sc-recovery`,
or explore the same models through the [local dashboard](dashboard.md). Keep
exported JSON reports for reproducibility. The preview is not a live
inventory management system or a substitute for operational validation.
