# Interactive simulation dashboard

The TypeScript/React dashboard uses the local FastAPI service. It launches
synthetic Monte Carlo runs, compares policies across stress scenarios, and
retrieves saved risk and training reports from the SQLite registry. There
are no embedded demo measurements or third-party analytics services.

For a containerized setup, see the [Docker deployment guide](deployment.md).

## Quickstart

Install Python 3.10+ and Node.js 22.12+ (Node 24 recommended). From the
repository root, start the API in one terminal:

```bash
python -m pip install -r requirements-api.txt
python -m uvicorn src.api:app_from_env --factory --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
cd dashboard
npm ci
npm run dev
```

Open http://127.0.0.1:5173. The Vite proxy forwards same-origin /api requests
to the local API on port 8000. Start a simulation, select a scenario, then
compare unit fill rate, mean and P95 cost, service failure and lost units.
The chart's dashed line shows the selected report's service target. JSON
exports contain the stored report, not a screenshot or invented data.
The history includes CLI-imported training runs; risk-only fields are
displayed as unavailable for those runs.
Imported [learned-policy stress reports](risk-analysis.md#learned-policy-robustness)
also display paired DQN/PPO cost differences against the nominal heuristic.

The optional Rust backend becomes selectable if the API has an executable
configured with RL_INVENTORY_KERNEL. See [API setup](api.md) and
[native replay](native-replay.md).

## Inventory optimization workspace

Select **Inventory optimization** to configure a target grid, service target,
tuning and held-out seed ranges, and optional scenario/cost parameters. It
calls `POST /api/v1/optimize` on the local API and displays the selected target,
held-out metrics, tuning-only Pareto frontier and all tuning candidates.
An infeasible search has no selected target or held-out metrics. Undefined
fill rates are excluded from the chart. JSON export contains the exact
returned report; optimization results are not persisted in experiment
history and are cleared when leaving the workspace. Only the selected
policy is evaluated on held-out seeds. See [policy optimization](policy-optimization.md).

## Multi-SKU planning workspace

Select **Multi-SKU planning** to add or remove up to 20 SKUs, edit their
candidate targets, service floors, capacity weights, demand and supplier
parameters, and set the shared weighted budget, horizon and seed ranges.
Other simulator parameters use the API defaults. The workspace calls
`POST /api/v1/portfolio-optimize` and displays the chosen allocation, held-out
service per SKU, total mean cost and tuning candidates. If no allocation
satisfies the tuning constraints, the dashboard reports infeasibility
without evaluating held-out seeds. JSON export contains the
exact returned report. Results are not persisted and are cleared when
leaving the workspace. The form checks the API’s combined allocation and
simulation work limits before submitting; reduce the settings identified in
the error message when either limit is exceeded.

The budget constrains weighted target positions, not physical inventory
capacity. Results are synthetic, not guarantees of real-world service.
See [portfolio optimization](portfolio-optimization.md).

## Two-echelon planning workspace

Select **Two-echelon planning** and load the editable synthetic JSON example.
Configure the central depot, retailer targets and service floors, lead times,
candidate targets, horizon and independent tuning/held-out seed blocks.
The workspace calls `POST /api/v1/echelon-optimize`. The network diagram
shows the supplier, depot and retailers; the report includes selected target,
mean held-out cost, retailer fill rates and tuning candidate comparisons.
An infeasible search omits held-out results. Export downloads the exact report,
and results are not persisted or retained on leaving the workspace.
See [two-echelon planning](echelon-planning.md) for model assumptions.

## Supplier disruption workspace

Select **Supplier disruption planning**, edit the depot and retailer JSON, and set the
fixed depot target, event start/duration/cap, horizon, episodes and seed.
The workspace compares normal and disrupted supplier capacity using the
same demand sequences. View aggregate service and paired cost/lost-unit
differences, the shaded event-period chart, rounded period metrics, phase
service and retailer service floors. An N/A marker distinguishes missing
fill rates (no demand) from zero service. Export downloads the unmodified
report with full evaluated configuration and unrounded report values.
Invalid input preserves the last successful report and identifies it in
the error banner; the header summarizes selected evaluated settings.
Reports are not persisted.
See [supplier disruption](echelon-disruption.md) for the model limitations.

## Recovery optimization workspace

Select **Recovery optimization** and edit the synthetic JSON configuration.
Define the fixed depot/retailer targets, supplier capacity event, positive
uplifts, recovery durations and disjoint seed blocks. Compare the full
tuning grid, including the fixed baseline, by cost and service feasibility.
The held-out table only compares the selected candidate and baseline.
The report states whether held-out floors were met; it never reselects.
Changed settings and rejected requests explicitly label retained results
as previous. Export downloads the exact report without persistence.
See [recovery optimization](recovery-optimization.md) for limitations.

## Build and verification

```bash
cd dashboard
npm ci
npm run build
npx playwright install chromium
npm run test:e2e
```

The Playwright suite starts a separate local backend with a temporary SQLite
database and a built frontend, creates a real risk report, compares visible
metrics with stored data, checks download and persistence, and verifies
mobile width and API-error recovery. Port 8000 and 4173 must be free.
On a machine with an installed Chromium executable, set
PLAYWRIGHT_CHROMIUM_EXECUTABLE to its path.

For local preview of the built bundle run npm run preview with the API
running, then visit http://127.0.0.1:4173.

The service remains a single-user local research tool without authentication.
Do not bind the API or development server to a public interface. A production
reverse proxy, authorization and deployment are separate concerns.

## Warehouse network planning

Open **Warehouse network** to run the multi-warehouse allocator against a
shared budget. The prefilled example matches the CLI's synthetic two-site
benchmark (North and South). Edit the warehouse JSON array to add sites, local
budgets and SKU configurations; edit shared capacity, episodes and seeds
separately. Select a warehouse card to filter the allocation table. The
candidate tables retain tuning results even when no feasible allocation exists.
Export the complete report as JSON. Failed requests preserve the previous
successful report; optimization runs are not written to the risk/training
registry. The API validates nested schemas and total work.

See [multi-warehouse planning](multi-warehouse-optimization.md) for the
input schema, seed independence and limitations. The weighted budget is a
target-position budget rather than a hard physical storage limit.

## Stock transfer recommendations

Open **Stock transfers** to plan direct single-SKU shipments between surplus
and shortage warehouses. The prefilled JSON example matches the stock transfer
CLI demo. Edit site stock, targets, shortage penalties, permitted lane
capacities and shipping costs. Submit to calculate recommendations; filter
the route display by warehouse and compare before/after stock against targets.
The cost panel shows no-transfer penalty, shipment costs, remaining shortage
penalty and total optimized cost. Export the complete JSON report.

The example recommends 50 units of transfers at 1,300 cents shipping cost
and 650 cents remaining shortage penalty. These are synthetic modeled values.
The endpoint does not execute shipments, modify records or persist experiments.
See [stock transfer optimization](stock-transfers.md) for model limits.


## Demand forecasting workspace (v0.4.0 research preview)

Select **Demand forecasting**, paste a daily demand CSV or load the
synthetic example, set the horizon, moving average window, seasonal
period and smoothing alpha, and compare forecasts. Inspect per-series
holdout MAE, RMSE, WAPE and signed mean error, then choose a model to
compare daily actuals against holdout predictions and unscored future
estimates. Short histories are retained with an explicit status. Editing
settings keeps the previous report clearly marked until a successful
comparison. The workspace exports JSON without saving a registry run.
The API accepts up to 10,000 bytes of UTF-8 CSV text. The workspace also
disables submission if the JSON-encoded request exceeds 16,384 bytes; JSON
escaping can enlarge newlines, quotes and tabs. Larger files use the CLI.
Use the [forecast evaluation guide](demand-forecast.md) for limitations.

## Procurement optimization workspace (v0.4.0 research preview)

Select **Procurement optimization**, load the synthetic example or edit the
JSON scenario, and run the allocator. The workspace reports ordered and
unmet units, capacity available before the deadline, per-supplier order
quantities and costs (including incurred fixed fees), and a cost breakdown
in integer cents. Late suppliers remain visible but are excluded from orders.

The example orders 60 units from North and 40 from South for 800 cents; the
cheaper Overseas supplier misses the five-day deadline. Unmet units may be
optimal under the configured penalty. These are modeled, not realized,
costs. Submission is blocked when the JSON input (sent unchanged to the API)
exceeds 16,384 UTF-8 bytes; the editor displays an explanation. The API
rejects duplicate JSON object keys, including nested supplier keys.
Edit inputs or load the example to clear old validation errors; the last
successful report is retained and marked when settings change. Export
the exact JSON report without storing it in the experiment registry.

See [procurement allocation](procurement.md) for assumptions and work limits.
No purchase orders are executed; use only synthetic or authorized local data.

## Forecast-driven replenishment workspace (v0.4.0 research preview)

Select **Replenishment planning**, paste a daily demand CSV and configure
the warehouse/SKU, explicit forecast model, horizon, usable on-hand stock,
confirmed inbound stock expected by horizon end, buffer, deadline and
supplier constraints. The synthetic example matches the CLI: 95 forecast
units plus buffer 15 minus on-hand 20 and inbound 10 yields 80 required;
North provides 60 units and South 20 units for a modeled 620 cents.

Inspect the selected model's daily future point forecasts and chronological
holdout metrics, aggregate calculation, supplier eligibility and purchase
costs. The last successful report remains available and is labeled after
changes or failed requests. Input edits clear obsolete errors. Download
the exact JSON report without saving it in the experiment registry.

Submission limits are 10,000 UTF-8 bytes for CSV text, 16,384 UTF-8 bytes for
configuration text and 16,384 bytes for the complete encoded request.
The editors show UTF-8 byte counters; their character caps count UTF-16 code
units. Configuration JSON is sent verbatim so duplicate keys are rejected by
the API rather than silently overwritten.
Use the CLI for larger inputs. See the [replenishment guide](replenishment-planning.md):
the aggregate target shortfall is not a daily stockout guarantee, buffer
is user-selected, and orders are not executed.


## Budget policy comparison (development preview)

Select **Budget policy comparison** to run the fixed no-order, order-up-to
and shortage-priority policies on matched seeded multi-SKU scenarios. The
included example has two synthetic SKUs, daily and episode purchasing caps,
and 20 scenarios. Edit the JSON to change the assumptions. Results include
mean total costs, mean purchasing spend as a share of the episode budget,
pooled unit fill rates, paired cost differences, and detailed SKU and episode
tables. Undefined fill or utilization rates are shown as a dash.

Use **Training results JSON** to open a local version 1
[budget RL](budget-rl.md) single-run `results.json` (up to 8 MiB).
The file stays in the browser; no training or checkpoint loading happens in
the API. The workspace checks matching scenario and SKU demand, budget (including the aggregate daily-cap bound for imports) and
SKU cost-component accounting in the displayed episode fields and reconstructs metrics
from them. It does not verify individual daily purchase transactions (not present in these reports), model provenance or all report fields.
Use **Benchmark summary JSON** to open the version 1 multi-seed benchmark
`summary.json` (up to 8 MiB). Compare DQN and PPO against the three fixed
policies, including cross-agent-seed mean and sample standard deviation of
cost, spending, service and projected action steps. The matched agent-seed
table shows PPO minus DQN mean cost. Negative differences mean lower modeled
cost; these are descriptive statistics on a fixed evaluation set, not
confidence intervals. The viewer reconstructs the cross-run statistics from
validated aggregate run rows, checks matching seed sets, budgets, baseline
episode accounting and consistency of reported paired cost differences.
It cannot independently verify learned episode outcomes or provenance from
the summary alone. Use per-run results files for learned SKU and episode details.
Importing either report does not change the simulation inputs or upload the
file. Export the displayed original report as JSON.
