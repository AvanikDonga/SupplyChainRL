# Methodological limitations and reproducibility

This project is an early research toolkit. Its experiments use explicit
synthetic inputs and documented assumptions. The software does not claim
production readiness, real-world predictive accuracy or policy superiority.

| Concern | Design response |
| --- | --- |
| Temporal leakage | Fit features using outcomes available strictly before a forecast cutoff; reserve held-out evaluation windows. |
| Unrealistic intervention effects | Model inventory state, supplier fill uncertainty, lead times and explicit action costs. |
| Confusing cost with stockouts | Record served and lost units separately from economic penalties. |
| Repeated realization in Monte Carlo tests | Generate independent seeded episodes and match the exogenous draws across policies within each scenario. |
| Ambiguous performance claims | Report sample counts, configuration, seeds, elapsed times and limitations; validate numerical parity. |
| Training reproducibility | Save model checkpoints and environment versions; perform smoke tests; larger learning experiments remain outstanding. |

The binary forecasting baseline reports Brier score and macro-averaged fill-rate
error on an untouched suffix of synthetic sequences. Inventory simulation
metrics report lost units, unit fill rate and synthetic cost. Neither metric
provides evidence of real supplier performance without appropriate validation.

Only distribute data, software and model artifacts for which sharing rights
have been confirmed. Use generated sample data by default.
