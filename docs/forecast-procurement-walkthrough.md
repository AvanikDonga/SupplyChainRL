# Forecast-to-procurement walkthrough (v0.4.0)

Reproduce the aggregate replenishment plan for the synthetic North warehouse
and Widget-A SKU. Use the [installation guide](installation.md) to install
from source. No external demand dataset, API key, GPU or native kernel is
required. Run examples from the repository root; keep generated reports in
a writable directory outside the checkout.

## 1. Validate the history

```bash
sc-demand-history --input examples/demand-seasonal.csv
```

The fixture contains 56 contiguous observations: 28 days each for two
warehouse/SKU pairs (North and South). A gap within a recorded series or
a duplicate daily observation is rejected rather than treated as zero.
Omissions at the first or last day cannot be detected without an expected
date range; verify those boundaries against the source records. The values
are fabricated, observed-demand inputs, not sales records.

## 2. Compare forecasts

```bash
sc-demand-forecast --input examples/demand-seasonal.csv --horizon 7 --window 7 --period 7 --alpha 0.3
```

Both series have a seven-day fixed-origin holdout. On this deliberately
periodic fixture the seasonal naive baseline has zero holdout MAE for North.
The separate refit forecasts 10, 12, 13, 14, 16, 22 and 8 units for January
29 through February 4, 2026. These predictions sum to 95. The model is
explicitly selected in the planning configuration, not automatically chosen
from the holdout results.

## 3. Calculate a requirement and allocate orders

```bash
sc-replenishment --history examples/demand-seasonal.csv --input examples/replenishment.json
```

| Aggregate netting step | Units |
| --- | ---: |
| Summed point forecast, rounded once | 95 |
| User-selected buffer | +15 |
| Target | 110 |
| Usable on-hand | -20 |
| Confirmed inbound by horizon end | -10 |
| Net requirement (minimum zero) | 80 |

Supplier delivery deadline: five days from January 28, 2026. The exact
optimizer chooses these orders:

| Supplier | Lead days | Capacity | Ordered units | Purchase cost (cents) |
| --- | ---: | ---: | ---: | ---: |
| North | 3 | 60 | 60 | 440 |
| South | 5 | 50 | 20 | 180 |
| Overseas | 7 | 100 | 0 | 0 |
| **Total** | | | **80** | **620** |

The target shortfall is zero. The no-purchase penalty would be 1,600 cents
under the synthetic 20-cent penalty per unmet unit. Neither value represents
a realized business saving.

## 4. Equivalent local API and dashboard

Install the API extra and start the trusted local API:

```bash
python -m pip install ".[api]"
python -m uvicorn src.api:app_from_env --factory --host 127.0.0.1 --port 8000
```

In a separate terminal from the repository root, build a JSON request and
submit it using the Python standard library:

```python
import json
from pathlib import Path
from urllib.request import Request, urlopen

payload = {
    "csv_text": Path("examples/demand-seasonal.csv").read_text(encoding="utf-8"),
    "config": json.loads(Path("examples/replenishment.json").read_text(encoding="utf-8")),
}
request = Request(
    "http://127.0.0.1:8000/api/v1/replenishment-plan",
    data=json.dumps(payload).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urlopen(request, timeout=30) as response:
    report = json.load(response)["report"]
assert report["replenishment"]["net_requirement_units"] == 80
assert report["procurement"]["purchase_cost_cents"] == 620
```

Alternatively follow the [dashboard guide](dashboard.md), select
**Replenishment planning**, load the synthetic example, calculate the plan
and export its JSON. The identical bounded core is used by the CLI,
local HTTP interface and dashboard. Planning reports are not persisted.

## Interpretation

The aggregate target does not prove stock availability on every future
day: receipts may occur later than demand, and demand can deviate from
the point forecast. The buffer is a chosen number, not statistically
calibrated safety stock; supplier lead time and capacity assumptions are
deterministic. The plan does not place purchase orders, guarantee service
or estimate operational savings. Read the [forecasting limitations](demand-forecast.md),
[netting limitations](replenishment-planning.md) and [procurement limits](procurement.md)
before adapting the workflow to authorized local data.
