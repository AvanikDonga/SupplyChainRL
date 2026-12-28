# Local REST API

The FastAPI service connects the synthetic simulator and SQLite experiment
registry. It supports creating risk runs, running single- and multi-SKU inventory optimization and two-echelon replenishment, and
reading stored risk or training reports. Training and external report imports remain CLI operations; the API
does not execute arbitrary commands, accept file paths, or train models.

## Quickstart

From the repository root, with Python 3.10+:

```bash
python -m pip install -r requirements-api.txt
python -m uvicorn src.api:app_from_env --factory --host 127.0.0.1 --port 8000
```

Visit http://127.0.0.1:8000/docs for interactive OpenAPI documentation.

The default database is experiments.sqlite3. Set RL_EXPERIMENT_DB in the
server environment to use another local database. The existing registry CLI
can import training reports into this database so they appear in the API.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | /api/v1/health | Verify SQLite access and native availability |
| POST | /api/v1/risk-runs | Generate and save a synthetic risk report |
| POST | /api/v1/optimize | Compare inventory targets, return a non-persisted optimization report |
| POST | /api/v1/portfolio-optimize | Allocate SKU targets under a shared planning budget |
| POST | /api/v1/network-optimize | Allocate location-SKU targets under local and network budgets |
| POST | /api/v1/stock-transfers | Recommend direct single-SKU stock transfers |
| POST | /api/v1/echelon-optimize | Search central depot targets against retailer service floors |
| POST | /api/v1/echelon-disruption | Compare matched normal and disrupted supplier-capacity scenarios |
| POST | /api/v1/budget-policy-comparison | Compare fixed multi-SKU policies under shared purchase caps (development preview) |
| POST | /api/v1/replenishment-plan | Connect a selected demand forecast to aggregate replenishment and procurement (v0.4.0 research preview) |
| POST | /api/v1/procurement-optimize | Recommend bounded single-SKU supplier allocations (v0.4.0 research preview) |
| POST | /api/v1/demand-forecast | Compare historical demand baselines (v0.4.0 research preview) |
| POST | /api/v1/recovery-optimize | Tune a temporary recovery buffer and independently evaluate the selected policy |
| GET | /api/v1/runs | List run metadata, optionally filtered by kind |
| GET | /api/v1/runs/{run_id} | Retrieve full stored JSON |
| GET | /api/v1/runs/{run_id}/metrics | Retrieve normalized policy metrics, optionally filtered by scenario |

Example request:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/risk-runs \
  -H 'Content-Type: application/json' \
  -d '{"episodes":20,"seed":42,"bootstrap_samples":50,"service_target":0.95}'
```

The response contains the content-derived run ID and the complete synthetic
report. Submitting the same settings returns the same stored ID. Fetch policy
metrics with the returned ID:

```bash
curl 'http://127.0.0.1:8000/api/v1/runs/RUN_ID/metrics?scenario=combined_stress'
```

## Inventory target optimization

```bash
curl -X POST http://127.0.0.1:8000/api/v1/optimize \
  -H 'Content-Type: application/json' \
  -d '{"targets":[0,10,20,30],"episodes":100,"service_target":0.95,"config":{"max_demand":8,"lead_time":2}}'
```

The response is `{"report": ...}` with candidate metrics, the tuning-only
Pareto frontier, selected target and separate held-out evaluation. See
[policy optimization](policy-optimization.md) for interpretation. This report
is **not stored** in the risk/training registry; there is no run ID. A valid
but infeasible grid returns HTTP 200 with a null selection and held-out result.

Provide 1–100 distinct integer targets (0–1,000,000), 2–500 episodes,
a service target in [0, 1], and optional nonoverlapping tuning/test seed
ranges (seed starts 0–2³²−1). Defaults match the CLI. The optional nested
`config` object accepts simulator parameters; omitted values use the default
configuration. Invalid configuration, overlapping seeds or excessive total
simulation/pipeline work return HTTP 422. Execution is Python-only and
shares the same single-process simulation lock as risk runs. No file paths
or arbitrary commands are accepted.

## Multi-SKU portfolio optimization

```bash
curl -X POST http://127.0.0.1:8000/api/v1/portfolio-optimize \
  -H 'Content-Type: application/json' \
  -d '{"capacity":90,"episodes":40,"skus":[{"sku_id":"A","targets":[10,20,30],"service_target":0.85},{"sku_id":"B","targets":[10,20,30],"space_per_unit":2,"service_target":0.85}]}'
```

The response is `{"report": ...}`, with candidate metrics, feasibility status,
selected targets, weighted capacity used and held-out evaluation per SKU.
A valid infeasible search returns HTTP 200 with `status: "infeasible"` and
`allocation: null`. The report is not persisted and no run ID is assigned.

Provide 1–20 unique SKU identifiers (1–64 ASCII letters, digits, underscores
or hyphens), 1–500 distinct integer targets per SKU (at most 500 total),
weighted planning capacity 0–10,000, and positive integer `space_per_unit`
up to 10,000. Each SKU may override its inventory configuration and service
floor; all must have the same horizon. The API accepts 2–500 episodes and
seed starts in 0–2³²−1; complete tuning and test blocks must be disjoint.
Core simulation and allocation work limits apply. Invalid requests return
422; execution shares the simulation lock with other endpoints.

This is a weighted target-position budget for independent synthetic SKUs,
not a physical storage capacity or production service guarantee. See
[portfolio optimization](portfolio-optimization.md) for details.

## Two-echelon replenishment

POST the JSON configuration defined in the [two-echelon guide](echelon-planning.md)
to `/api/v1/echelon-optimize`. The dashboard's **Load example** button provides
a complete editable request. The response is `{"report": ...}` and includes
all tuning candidates, the selected central depot target, and held-out retailer
metrics only if a feasible tuning target exists. No report is persisted.
The API limits episodes to 2–500 and seed starts to 0–2³²−1; the core also
enforces unique retailer IDs and targets, disjoint seed blocks and its combined
simulation-work budget. Invalid configuration returns 422; execution shares the
simulation lock and returns 429 if busy. Only fixed downstream targets are
supported; this is not an inventory dispatch service.

## Supplier capacity disruption

POST the [disruption example JSON](echelon-disruption.md#input) to
`/api/v1/echelon-disruption`. The report returns normal and disrupted results,
paired cost and lost-unit differences, retailer fill rates and period/phase
service. A fixed target is evaluated on matched demand seeds; no target is
optimized. API limits episodes to 2–500 and seed starts to 0–2³²−1.
The event must fit within the horizon, its purchase cap cannot exceed
the depot cap, and the core simulation-work limit applies. Invalid input
returns 422, concurrent simulations return 429, and execution errors return
a redacted 503. The endpoint does not persist reports.

## Recovery policy optimization

POST the [recovery example](recovery-optimization.md) with depot and retailer
settings to `/api/v1/recovery-optimize`. The endpoint evaluates the baseline
and up to 99 distinct uplift-duration combinations on tuning seeds. Only
the selected policy and baseline are evaluated on non-overlapping test
seeds, and infeasible searches return null held-out results.
API limits episodes to 2–500 and seed starts to 0–2³²−1. Core horizon,
event, candidate and simulation-work limits apply. The request rejects
more than 99 uplift-duration combinations before simulation with a 422
and the safe error type `recovery_policy_grid_limit`. Other invalid requests
return 422, concurrent simulations return 429, execution failures return a
redacted 503. Reports are not persisted.

## Optional native execution

Build the Rust executable using the instructions in
[native replay](native-replay.md). Set RL_INVENTORY_KERNEL to the executable
on the server before starting Uvicorn. Use request fields backend="rust"
and workers=4. Clients cannot set the executable or database paths.
The health endpoint indicates whether the native executable is available.

## Limits and errors

- 2–500 episodes per scenario and policy, 1–500 bootstrap samples, 1–8 workers.
- Workers greater than one require the Rust backend.
- A single server process admits one synchronous simulation at a time.
  Additional concurrent simulations return HTTP 429.
- Malformed requests return 422 (including invalid/non-finite JSON numeric
  values). Request-schema validation errors include field locations and error
  types without echoing raw input or validation context. Missing records return
  404, and unavailable
  execution or storage returns 503 without exposing internal paths.
- Run lists are bounded to 100 records. Report content is not paginated.

This is a **single-user, local development service**, not an authenticated
or production-ready network service. Keep the bind address on loopback,
use one server process, and do not expose it to untrusted users. The
concurrency limit is process-local and is not distributed rate limiting.
There is no body-size middleware, TLS, authentication, tenant isolation,
or authorization for stored reports. Use only synthetic or authorized data.

The API tests exercise actual Python simulation and SQLite storage; CI also
runs the native Rust endpoint and compares results against the reference.

## Warehouse network optimization

```bash
curl -X POST http://127.0.0.1:8000/api/v1/network-optimize \
  -H 'Content-Type: application/json' \
  -d '{"warehouses":[{"warehouse_id":"North","capacity":30,"skus":[{"sku_id":"A","targets":[10,20,30],"service_target":0.1}]},{"warehouse_id":"South","capacity":30,"skus":[{"sku_id":"A","targets":[10,20,30],"service_target":0.1}]}],"capacity":50,"episodes":3}'
```

Returns `{"report": ...}` with the same schema as the [network CLI](multi-warehouse-optimization.md).
API-specific limits are 2–500 episodes and 32-bit nonnegative seeds.
The request uses strict nested schemas, local and network capacity constraints,
bounded simulation and search work, and shared simulation locking.
An infeasible tuning allocation returns HTTP 200 with null allocation;
invalid configuration returns 422, concurrent simulation returns 429, and
internal failure returns 503 without exposing implementation error text.
Reports are not persisted.

## Stock transfer recommendations

```bash
curl -X POST http://127.0.0.1:8000/api/v1/stock-transfers \
  -H 'Content-Type: application/json' \
  -d '{"sites":[{"warehouse_id":"A","stock":10,"target":5,"shortage_cost_cents":1},{"warehouse_id":"B","stock":0,"target":5,"shortage_cost_cents":100}],"lanes":[{"origin":"A","destination":"B","capacity":5,"unit_cost_cents":10}]}'
```

Returns `{"report": ...}` with the [stock transfer CLI schema](stock-transfers.md).
Strict nested schemas enforce site/route field types and numerical limits;
core validation rejects duplicate or unknown endpoints and excessive work.
An admissible configuration can yield an empty transfer list (HTTP 200).
Invalid configuration returns 422, concurrent simulations 429, internal
failure 503. The endpoint is read-only with respect to stored experiments
and does not execute shipments or modify inventory.


## Demand forecasting (v0.4.0 research preview)

POST `/api/v1/demand-forecast` accepts a JSON object with `csv_text` (daily
demand CSV), optional integer `horizon` (1–90), `window` and `period`
(1–365), and numeric `alpha` (0 < alpha <= 1). Defaults are 7, 7, 7, 0.3.
The local HTTP interface limits CSV content to 10,000 UTF-8 bytes; the
Compose proxy also limits the encoded request body to 16 KiB. Larger
datasets can use the CLI (1 MB CSV limit). Malformed input returns 422
without echoing raw values. Report shape matches the
[forecast CLI](demand-forecast.md), wrapped as `{"report": ...}`. Reports
are not stored in the experiment registry. The service is unauthenticated
and intended only for trusted local use.

## Procurement optimization (v0.4.0 research preview)

POST `/api/v1/procurement-optimize` accepts the same strict JSON object as the
[procurement CLI](procurement.md): one SKU, required units, deadline,
shortage penalty and 1–12 suppliers with capacities, integer-cent costs and
deterministic lead times. All fields are required. The exact bounded core
rejects duplicate suppliers and oversized work; the endpoint also rejects
duplicate JSON object keys at every nesting level. An optimum with unmet units
is a successful HTTP 200 result, not a validation failure.

The response wraps the CLI report as `{"report": ...}`. Invalid configuration
returns 422 with a `detail` list of validation errors (`loc`, `msg`, `type`);
malformed and duplicate-key JSON use `json_invalid`. Concurrent simulation
returns 429; internal optimization errors return 503 without exposing raw
values. The endpoint shares the simulation lock, never places orders and does
not persist reports. The Compose proxy
limits requests to 16 KiB. Trusted local use only.

## Forecast-driven replenishment (v0.4.0 research preview)

POST `/api/v1/replenishment-plan` requires an object with `csv_text`
(valid daily history, at most 10,000 UTF-8 bytes) and `config` (the exact
JSON configuration documented in [replenishment planning](replenishment-planning.md)).
All configuration fields are required; the selected warehouse/SKU and model
are explicit. The endpoint returns the CLI-compatible report as
`{"report": ...}`, including forecast, aggregate netting and procurement.
It accepts a plan with unmet target units as HTTP 200, while missing or
insufficient selected history, invalid config or excessive work returns
422. A busy shared simulation lock returns 429; internal planning errors
return 503. No plans or orders are persisted or executed. Raw invalid
input values are not echoed. Duplicate JSON keys at any nesting level and
malformed JSON return 422 with a redacted `json_invalid` error. Both the
endpoint and Compose proxy cap the encoded request at 16 KiB; oversized
requests return 413 before typed model parsing, including direct API calls.
Use the CLI for larger histories; trusted local use only.


## Budget policy comparison (development preview)

POST `/api/v1/budget-policy-comparison` accepts the exact JSON contract used by
[budget-policy baselines](budget-policy-baselines.md), including SKU
configurations, targets, both purchasing caps and explicit evaluation seeds.
The request must use `Content-Type: application/json`; the raw body is limited to 16 KiB and duplicate keys are rejected. The existing
simulation-work limit and shared simulation lock apply. Returns
`{"report": ...}` with the same paired episodes and metrics as the CLI.
Unsupported media types return 415, invalid bodies/configuration 422, larger bodies 413,
and concurrent simulations 429. Execution failures return 503 with the redacted
message `Comparison failed.`. Results are not persisted. The endpoint does not
train or load RL models, and does not execute purchases.
