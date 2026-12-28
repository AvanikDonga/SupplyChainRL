# Forecast-driven replenishment planning (development preview)

This workflow connects the validated daily demand history,
[forecast evaluation](demand-forecast.md) and [procurement allocation](procurement.md)
for one warehouse/SKU. It is an aggregate, deterministic planning example,
not a daily inventory simulation or an executed purchase order.

```bash
python -m src.replenishment_planning --history examples/demand-seasonal.csv --input examples/replenishment.json
```

Use the same arguments with `sc-replenishment` after installing the
development package. Both files are bounded to 1 MB. Duplicate JSON object
keys are rejected at every nesting level. The JSON requires
warehouse and SKU IDs, one explicit model name (historical_mean,
trailing_mean, exponential_smoothing or seasonal_naive), horizon, window,
period, alpha, usable on-hand units at the last observation, confirmed inbound
units expected by the horizon end, user-selected buffer units,
deadline_days, shortage_cost_cents and suppliers. The forecasting and
procurement guides define their respective input limits. The deadline is
0–horizon days from the forecast origin; it is a delivery cutoff, not a
promise that stock is available when daily demand occurs. The inventory
values must refer to the same SKU and warehouse, and existing inbound units
must not be counted again as newly recommended orders.

## Calculation

1. Validate the entire demand CSV, then evaluate the four models on the
   selected warehouse/SKU only and refit on all of its observations. Select the explicitly named model, not whichever
   model scores best on the holdout. Absent or insufficient selected history
   is rejected.
2. Aggregate the selected model's unscored future point forecasts, then
   round upward once. Historical and trailing means use exact rational
   aggregates of integer observations. Exponential smoothing uses an exact
   rounding decision with the decimal representation of alpha: bounded
   precision intervals settle ordinary cases, with exact decimal arithmetic
   for ambiguous boundaries. Daily display forecasts remain floating-point. Seasonal naive sums its
   integer observations. Add the
   user-provided buffer to establish a target.
3. Subtract usable on-hand and confirmed inbound units, flooring the
   aggregate net requirement at zero. Reject net requirements above 2,000
   rather than truncating the optimizer input.
4. Allocate the net requirement with the exact single-deadline supplier
   optimizer. Report its chosen orders, costs and target shortfall. A
   nonzero shortfall can be optimal when the configured penalty is low.

The synthetic example uses the North / Widget-A seasonal naive forecast.
The forecast origin is January 28, 2026, and the seven future daily
predictions sum to 95 units. Add a 15-unit buffer (target 110), subtract
20 on-hand and 10 confirmed inbound units (available 30), leaving an
80-unit aggregate net requirement. North supplies 60, South supplies 20,
and the cheaper Overseas supplier misses the five-day deadline.
The modeled purchase cost is 620 cents and target shortfall is zero.

The report includes the forecast origin, explicit model/settings and
holdout metrics, daily future point predictions, netting arithmetic and
complete procurement report. Holdout metrics do not independently validate
a model chosen after viewing those same scores. Unscored future predictions
are not observed demand, the buffer is not calibrated safety stock and
the target shortfall is not a forecast service level. The aggregate model
does not track inventory during the horizon, dated receipts, cancellations,
stock reservations, capacity shared across SKUs, stockout risk, uncertain
demand or supplier reliability. Do not interpret a zero aggregate shortfall
as a guarantee of no daily stockouts. Use synthetic or authorized local
data and review recommendations before any operational decision.
