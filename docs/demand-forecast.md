# Historical demand forecasting (development preview)

Compare four dependency-free baselines using the validated
[daily demand CSV contract](demand-history.md). Each warehouse/SKU is modeled
independently, in calendar days.

| Model | Fixed-origin forecast |
| --- | --- |
| Historical mean | Average of all available training observations |
| Trailing mean | Average of the final window of training observations, held constant across the horizon |
| Simple exponential smoothing | Level updated as alpha × latest observation + (1 − alpha) × previous level, initialized with the first observation |
| Seasonal naive | Repeat the final seasonal cycle, using the requested period |

## Evaluation and example

```bash
python -m src.demand_forecast --input examples/demand-seasonal.csv --horizon 7 --window 7 --period 7 --alpha 0.3
```

After installing the development package, the same arguments work with
`sc-demand-forecast`. The example contains two fictitious warehouse/SKU
series, each with four weeks of exactly repeated daily demand; the final
week is reserved for evaluation. The seasonal naive baseline achieves
zero holdout error on this deliberately periodic fixture. This illustrates
the implementation, not evidence of practical forecasting accuracy.

For each series, the last horizon days are the holdout. All four models are
fit on the preceding observations; the entire holdout is predicted from one
fixed origin without consuming holdout observations or updating the
models during scoring. The output includes the training cutoff, holdout
dates and actuals, each model's predictions, and the following metrics:

- MAE: mean absolute error in demand units.
- RMSE: root mean squared error in demand units.
- WAPE: summed absolute errors divided by total actual demand, reported as
  a fraction (not a percentage); JSON null when actual demand sums to zero.
- Mean error: forecast minus actual, in demand units (positive indicates
  overforecast).

Separately, each model is refit on all available observations to produce
unscored future predictions for the next horizon days. Fractional values
are expected-demand estimates, not integer order quantities. The final
observation defines the forecast origin, not the current date.

Horizon is 1–90 days; window and seasonal period are 1–365 days; alpha
must be greater than zero and at most one. Each evaluated series must have
at least horizon + max(window, period, 2) observations. Shorter series are
reported explicitly as insufficient history, not silently discarded.
Different series may have different forecast dates and units; scores are
not pooled across them.

The parameters are fixed user inputs, not estimated from the holdout. Do
not treat a model chosen after viewing this holdout as independently
validated: use separate tuning and final test periods before deploying it.
The baselines do not estimate uncertainty, detect seasonality
automatically, model trends, holidays, promotions, stockout-censored sales
or causal regressors. This is an evaluation and point-forecast tool, not
a production planning or procurement system. Run locally; keep real
demand files and reports outside the repository.
