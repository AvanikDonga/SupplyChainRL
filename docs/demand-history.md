# Daily demand history (v0.4.0 research preview)

Use a local UTF-8 CSV to validate observed demand before fitting future
forecasting models. This is a descriptive summary, not a forecast or an
inventory recommendation. It is distinct from supplier fulfillment data.

| Column | Required meaning |
| --- | --- |
| date | Calendar day in YYYY-MM-DD format, already aggregated in the business's chosen timezone |
| warehouse_id | Warehouse identifier, 1–64 ASCII letters/digits/dots/underscores/hyphens; first character alphanumeric |
| sku_id | SKU identifier, same constraints as warehouse_id |
| demand_units | Nonnegative integer units of actual requested demand, at most 1,000,000 per day |

Each warehouse/SKU pair must have exactly one observation per calendar day
between its first and last dates. Order is irrelevant; duplicate days,
missing interior days, unknown columns and malformed values are rejected.
The validator cannot detect omissions at the first or last day without an
expected date range; verify boundaries independently. Supply explicit zero
observations only for days with known zero demand. Different
pairs may have different date ranges; no cross-series alignment or
imputation is performed. The input is limited to 1 MB, 10,000 observations
and 256 warehouse/SKU pairs.

From a source checkout:

```bash
python -m src.demand_history --input examples/demand-history.csv
```

After installing the source package:

```bash
sc-demand-history --input examples/demand-history.csv
```

The bundled fixture is entirely synthetic. It contains eight observations
across two warehouses. North has 40 demand units over four days (mean 10,
one zero-demand day), and South has 32 over four days (mean 8).

The JSON summary reports date coverage, total, mean, peak and zero-demand
days per warehouse/SKU, with deterministic series ordering. It does not
compare different units of measure or aggregate quantities across SKUs.
Sales or fulfilled quantities may underestimate demand during stockouts;
do not substitute those quantities without documenting the limitation.
Returns, corrections, unobserved demand and measurement-unit conversions are
outside this contract. No forecast accuracy is claimed, and no input
history is uploaded by the command. Keep actual business data and
generated reports outside the repository.

For a separate chronological baseline comparison, see [demand forecasting](demand-forecast.md).
