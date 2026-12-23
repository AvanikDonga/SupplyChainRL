# Multi-warehouse inventory planning

When inventory planners allocate replenishment targets to several warehouses,
each warehouse may have its own space allowance and all locations may share a
network planning limit. This module chooses one discrete order-up-to target per
location-SKU under both limits and a minimum aggregate fill rate per location-SKU.

## Quickstart

From the repository:

```bash
python -m src.network_optimization --demo > network-report.json
python -m src.network_optimization --input network.json
```

From an installed wheel:

```bash
sc-network --demo
sc-network --input network.json
```

Example input (save as `network.json`):

```json
{
  "capacity": 40,
  "episodes": 20,
  "tuning_seed": 1200000,
  "test_seed": 1300000,
  "warehouses": [
    {
      "warehouse_id": "North",
      "capacity": 25,
      "skus": [
        {"sku_id": "A", "targets": [10, 15, 20, 25], "service_target": 0.8}
      ]
    },
    {
      "warehouse_id": "South",
      "capacity": 30,
      "skus": [
        {
          "sku_id": "A",
          "targets": [5, 10, 15],
          "service_target": 0.8,
          "space_per_unit": 2,
          "config": {"max_demand": 5, "supplier_fill_prob": 0.7}
        }
      ]
    }
  ]
}
```

The same SKU identifier can be used at different warehouses, but must be unique
within each warehouse. Identifiers are case-sensitive. Config values default to
the [inventory simulator](inventory-simulator.md) defaults. Capacity values are
nonnegative integer normalized planning units; each target uses
`target_units * space_per_unit` of the warehouse and network budgets. The weight
defaults to one and the service target defaults to 0.9. All scenarios must share
a horizon with costs in integer cents.

## Method and interpretation

1. Sort warehouse and SKU IDs and assign disjoint tuning and held-out seed blocks
   to each location-SKU. Every candidate for that location-SKU uses the same
   tuning seeds.
2. Simulate each candidate and keep candidates that meet the specified tuning
   aggregate fill-rate floor (undefined fill rate is ineligible).
3. Use exact multiple-choice dynamic programming to compute the minimum cost at
   each attainable occupied capacity for each location. Convolve these local
   frontiers subject to the shared network budget. The objective is the sum of
   tuning episode costs; ties favor lower total occupancy, then the
   lexicographically smaller target vector in sorted location-SKU order.
4. Evaluate the selected targets on separate held-out seeds, with no
   reselection even if service floors are missed.

The JSON result includes all tuning candidates and seed starts; the allocation
includes local and network occupancy, mean total cost in cents per episode,
held-out metrics and a flag indicating whether every held-out service floor was
met. If no tuning-feasible combination exists, status is `infeasible` and
`allocation` is null; no held-out simulation is performed. Feasibility refers
to the tuning sample, not a guarantee of future performance.

The bundled demo uses 40 episodes per location-SKU per evaluation,
with 50 North units, 40 South units and 70 network units available:

| Warehouse | SKU | Target | Weight | Planning units used | Held-out fill rate |
| --- | --- | ---: | ---: | ---: | ---: |
| North | A | 20 | 1 | 20 | 96.34% |
| North | B | 10 | 2 | 20 | 88.69% |
| South | A | 15 | 1 | 15 | 93.84% |
| South | C | 15 | 1 | 15 | 99.73% |

North uses 40/50; South uses 30/40; the network uses 70/70. The summed mean
tuning cost is 11,440.85 cents and held-out cost is 11,481.25 cents per episode.
All four held-out aggregate fill rates exceed their synthetic 80% floors.
These are deterministic synthetic example results, not measured business savings.

## Limitations

- Budgets constrain weighted target inventory positions, not actual physical
  storage occupancy or daily orders.
- Each location-SKU is a separate lost-sales simulation; there is no shared
  supplier disruption, correlated demand, transfer, routing, fulfillment
  assignment or upstream replenishment model.
- Optimality applies only to the supplied discrete candidates and simulated
  tuning objective. No population-level service guarantee is implied.
- Inputs are limited to 2–10 warehouses, 20 total location-SKUs, 500 candidate
  targets, 10,000 capacity units, 2–10,000 episodes, a 1 MB CLI input and
  conservative simulation/search-work bounds. Oversized requests are rejected.
