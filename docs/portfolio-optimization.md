# Multi-SKU inventory target allocation

Optimize a portfolio of synthetic inventory items with a shared planning
capacity and an individual aggregate fill-rate floor for each SKU. Unlike
independent single-item searches, this selects a combination of order-up-to
targets jointly when not all individually preferred targets fit.

The capacity constraint is the sum of each selected target multiplied by
its integer capacity weight. This is a **weighted target-position budget**,
not a hard cap on physical on-hand inventory, arrivals or warehouse
occupancy: delayed receipts, initial stock, and inventory dynamics may
differ from the target. All items share a horizon and currency unit (cents).
They have independent synthetic demand and supplier draws, not correlated
disruptions, shared suppliers, cross-SKU substitution or a common real-time
ordering limit.

## Quick start

From the repository root (Python 3.10+, no third-party runtime dependencies):

```bash
python -m src.portfolio_optimization --demo
```

After installing the Python package, the equivalent command is `sc-portfolio --demo`.

Or provide a JSON file:

```json
{
  "capacity": 70,
  "episodes": 40,
  "tuning_seed": 500000,
  "test_seed": 600000,
  "skus": [
    {
      "sku_id": "A",
      "targets": [10, 15, 20, 25, 30],
      "service_target": 0.85,
      "space_per_unit": 1,
      "config": {"max_demand": 8}
    },
    {
      "sku_id": "B",
      "targets": [10, 15, 20, 25, 30],
      "service_target": 0.85,
      "space_per_unit": 2,
      "config": {"max_demand": 10, "supplier_fill_prob": 0.6}
    }
  ]
}
```

```bash
python -m src.portfolio_optimization --input portfolio.json
```

Omitted configuration fields use the reference simulator defaults. Use
synthetic inputs or only data that you are authorized to process. The CLI
does not persist results; redirect output if needed.

## CSV scenario input and allocation export

For spreadsheet-based planning, save a UTF-8 CSV with one SKU per row:

```csv
sku_id,targets,service_target,space_per_unit,max_demand,supplier_fill_prob
A,10;15;20;25;30,0.85,1,8,0.8
B,10;15;20;25;30,0.85,2,10,0.6
```

Run the same optimizer with CSV input, returning the full JSON report by
default. No extra dependencies or external services are needed:

```bash
python -m src.portfolio_csv --input portfolio.csv --capacity 70 --episodes 40
python -m src.portfolio_csv --input portfolio.csv --capacity 70 --episodes 40 --format csv > allocation.csv
```

Use `--tuning-seed` and `--test-seed` to reproduce alternate seed blocks.
The CSV requires unique `sku_id` and `targets` columns. Targets are
semicolon-separated integers; optional columns are `service_target`,
`space_per_unit`, and all ten simulator configuration field names
(`horizon`, `initial_stock`, `max_order`, `max_demand`, `lead_time`,
`supplier_fill_prob`, `holding`, `shortage`, `unit_order`, `fixed_order`).
Omitted or blank optional fields use the same defaults as JSON input.
Surrounding cell whitespace is trimmed. UTF-8 BOM, quoted CSV cells and LF
or CRLF records are supported. Duplicate or unexpected headers, invalid
numbers, bad row lengths, files above 1 MB, and portfolios above core
limits are rejected; see the optimizer constraints below. This is a
scenario specification, not an importer for raw historical sales records.

The compact output contains one row per SKU: overall feasibility and
weighted planning budget, selected target, SKU capacity use, tuning and
held-out fill/cost, seed starts and held-out service-floor outcome. Fill
rates are fractions, and costs are synthetic integer-cent-based metrics.
Infeasible allocations and undefined metrics have empty cells rather
than zero. Portfolio-level capacity fields repeat on each row; do not sum
them across SKUs. IDs beginning with a hyphen are prefixed with an
apostrophe in the CSV summary to prevent spreadsheet formula evaluation;
the exact identifier remains in the full JSON report. Use JSON when
candidate details and original identifiers are required. The summary is
not designed to be re-imported as a scenario specification.

## Selection and validation

For each SKU, simulate every candidate target on the same SKU-specific
tuning seeds. SKU IDs are ordered canonically and each receives a disjoint
seed block. SKU-specific test blocks are also disjoint from every tuning
block. A candidate is eligible only when its aggregate unit fill rate
meets that SKU's floor; no-demand outcomes have undefined fill and are
ineligible.

The multiple-choice knapsack dynamic program minimizes summed tuning
episode cost using exact integer cents, choosing exactly one eligible
target per SKU at or below capacity. Because all items use equally many
episodes, this also minimizes summed mean cost. Equal costs prefer lower
used capacity, then lexicographically smaller targets in SKU-ID order.
Optimality is exact **only over the supplied grids and tuning simulations**.
The chosen combination alone is evaluated on held-out seeds, without
reselection if a service target fails on the held-out sample. An
infeasible portfolio returns `allocation: null` and does not run held-out
evaluations.

The report includes per-SKU candidate costs, fill and tail-risk metrics,
selected and held-out performance, planning capacity used and remaining,
and summed mean cost. Tail-risk values remain per SKU; the implementation
does not estimate correlated portfolio risk. It supports up to 20 SKUs,
500 total candidate targets, 10,000 planning capacity units and bounded
simulation and allocation work. It is available as a Python function, CLI, [local REST API](api.md) and
[dashboard workspace](dashboard.md). The portfolio search does not use the
Rust replay backend.

## Reproduce the bundled sample CSV

The [bundled synthetic scenario](../examples/portfolio.csv) contains exactly
the three SKUs in the built-in demo. From the repository root:

```bash
python -m src.portfolio_csv --input examples/portfolio.csv --capacity 75 --episodes 40 > portfolio-report.json
python -m src.portfolio_csv --input examples/portfolio.csv --capacity 75 --episodes 40 --format csv > allocation.csv
```

With default seeds, the full JSON report is identical to the built-in
`--demo` report. Use the summary CSV in a spreadsheet or downstream
analysis tool. Do not interpret synthetic costs as real savings.

## Reproducible example

The built-in three-item demo uses a shared capacity of 75, 40 tuning and
40 held-out episodes per SKU, and 85% aggregate service floors.

| SKU | Selected target | Capacity weight | Capacity used | Tuning fill | Held-out fill |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 15 | 1 | 15 | 85.03% | 86.47% |
| B | 25 | 2 | 50 | 93.75% | 94.91% |
| C | 10 | 1 | 10 | 89.24% | 87.44% |
| Total | | | 75 | | |

The summed tuning mean cost is 10,891.15 synthetic cents per episode and
the held-out mean is 10,685.50. With capacity 80 the tuning-optimal target
for A increases to 20 and the joint tuning cost falls to 10,482.53 cents.
At capacity 70 the demo is infeasible under its supplied grids and service
floors. These are synthetic sample outcomes rather than commercial savings,
guaranteed service levels or recommended real purchasing quantities.

Tests compare the allocator with exhaustive enumeration across randomized
small grids, verify stable tie-breaking and exact integer comparisons,
check seed isolation and no held-out reselection, and exercise infeasible
and invalid inputs.
