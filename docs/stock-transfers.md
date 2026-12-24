# Inter-warehouse stock transfers

A warehouse may have stock above its target while another is short of its
target. This module recommends immediate direct transfers of a single SKU
when the avoided target-shortage penalty outweighs shipping cost.

## Run

```bash
python -m src.stock_transfers --demo
python -m src.stock_transfers --input transfers.json
# Installed package:
sc-transfers --demo
```

Example input:

```json
{
  "sites": [
    {"warehouse_id": "North", "stock": 70, "target": 40, "shortage_cost_cents": 100},
    {"warehouse_id": "South", "stock": 10, "target": 35, "shortage_cost_cents": 150}
  ],
  "lanes": [
    {"origin": "North", "destination": "South", "capacity": 20, "unit_cost_cents": 20}
  ]
}
```

Stock, target and lane capacity are whole units. Penalties and shipment cost
are nonnegative integer cents per unit. Warehouse IDs are unique; directed
lanes must have unique endpoint pairs. Two to twelve sites are supported,
with up to 132 lanes, up to 10,000 units per site/lane and a conservative
search-work limit. Files larger than 1 MB are rejected.

## Optimization

Only initial surplus sites ship, and only initial deficit sites receive.
The objective is shipping cost plus the penalty for remaining target
shortages. Every donor keeps at least its initial target, each receiver gets
at most its initial deficit, and lane capacities are enforced. There is no
obligation to ship when the marginal cost equals or exceeds the benefit.

The network formulation adds a source linked to donors by available surplus,
direct donor-to-recipient arcs with lane capacities and shipping costs, and
recipient-to-sink arcs with deficit capacities and negative unit shortage
penalties. Successive shortest negative-cost residual paths minimize the sum
of transfer and residual shortage costs. Reverse arcs permit a prior shipment
choice to be reallocated. Search stops when no strictly improving path remains;
among equal total costs it avoids additional volume. Sorted IDs make repeated
runs independent of input ordering. The report includes transfers, before/after
stock, unmet targets and cost components.

## Synthetic demonstration

| Warehouse | Initial stock | Target | Final stock | Remaining shortfall |
| --- | ---: | ---: | ---: | ---: |
| North | 70 | 40 | 40 | 0 |
| West | 45 | 25 | 25 | 0 |
| South | 10 | 35 | 35 | 0 |
| East | 5 | 35 | 30 | 5 |

50 units are transferred. Baseline aggregate shortage penalty is 7,650 cents.
The optimized plan incurs 1,300 cents of shipping and 650 cents of remaining
shortage penalty, for a total of 1,950 cents and a modeled reduction of 5,700
cents. These results are for synthetic inputs, not realized savings.

## Limitations

This is a static planning snapshot, not a simulation of transportation,
demand or purchase orders. A target is a user-supplied desired stock level
for the same SKU, not a forecast or a service guarantee. All shipments are
assumed to arrive immediately, without loss. There are no shared multi-SKU
lane constraints, couriers, indirect routes, fixed shipment charges, vehicle
scheduling, storage occupancy constraints or lead-time uncertainty. The
penalty represents a planning preference, not actual lost revenue.
