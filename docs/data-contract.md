# Point-in-time data contract

The input is one row per completed/finalized order outcome, with unique order IDs. This is a synthetic-friendly demonstration contract, not a validated production integration.

| Field | Semantics |
| --- | --- |
| order_id | Unique stable identifier |
| supplier_id, sku_id | Nonempty pair identifiers |
| ordered_at | Order creation timestamp, ISO-8601 with timezone |
| observed_at | Time the final received quantity first became known, ISO-8601 with timezone |
| ordered_qty | Finite positive decimal |
| received_qty | Finite nonnegative decimal; overfill allowed |

Binary full fill is received quantity >= ordered quantity. Cancellation, multiple receipts, corrections, returns, units of measure and inventory stockouts are outside the current contract. A supplier shortfall is not in itself an inventory stockout.

## Evaluation protocol

At forecast cutoff T, aggregate only orders created and whose outcomes were available strictly before T. Freeze pair features; they are not refreshed during the test window. Evaluate orders created in [T, test_end) once their final outcomes are known by the explicit evaluation_as_of date. Pending outcomes and mature orders for insufficient-history pairs are reported separately, along with test coverage. Pending and cold-start orders are excluded from metrics; this can cause selection bias. The baseline predicts full-fill probability; report macro-averaged per-pair fill-rate MAE and Brier score. Absent scores are JSON null, not zero.

## Generated data

The demo creates 20 fictitious supplier/SKU pairs, 60 daily orders per pair, 1–7 day outcome delays and seeded Bernoulli fill probabilities. All inputs are generated and the dataset is not representative evidence about real suppliers.

Run from the repository root:

```bash
python -m src.order_demo --generate /tmp/fillrate-orders.csv --seed 42
python -m src.order_demo --input /tmp/fillrate-orders.csv
```

Use paths outside the repository or ignore generated local datasets to avoid accidentally committing sensitive data. All timestamps and split boundaries can be overridden on the CLI.
