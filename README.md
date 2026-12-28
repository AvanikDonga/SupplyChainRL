# SupplyChainRL

**Smarter inventory decisions under uncertainty.**

SupplyChainRL is a research toolkit for exploring supplier fulfillment risk, inventory replenishment policies and service-cost trade-offs using synthetic scenarios.

## What can you do with it?

- Compare inventory strategies under supplier disruptions, demand surges and low initial stock.
- Stress-test policies before considering operational deployment.
- Measure fill rate, stockouts, service failure probability and synthetic inventory costs.
- Train and evaluate DQN/PPO against transparent heuristic baselines.
- Optimize multiple SKU replenishment targets under a shared weighted planning budget.
- Allocate replenishment targets across warehouses and compare direct stock transfer recommendations.
- Evaluate two-echelon supplier interruptions and temporary recovery buffers on independent held-out demand scenarios.
- Use a local dashboard, REST API or CSV scenario input and export allocation reports.

The research preview is designed for operations researchers, supply-chain engineers and students. It does not promise cost savings or real-world forecast accuracy.

**Status:** early reproducible research toolkit for synthetic inventory experiments. It is not a production forecasting or purchasing system.

## Run locally with Docker

```bash
docker compose up --build -d --wait
```

Open http://127.0.0.1:8080 to use the dashboard with the FastAPI, Python
and native Rust simulation backends. Experiments persist in a named SQLite
volume. See the [deployment guide](docs/deployment.md) for setup,
verification and local-only security boundaries.

## Install the Python toolkit locally

From an authorized checkout, create a virtual environment and install the
development package:

```bash
python -m pip install .
sc-risk --episodes 20 > risk.json
sc-registry --db experiments.sqlite3 import risk.json
sc-registry --db experiments.sqlite3 list
```

The core package has no third-party runtime dependencies. Optional
`.[gym]`, `.[training]` and `.[api]` extras install the corresponding Python
integrations. See [installation](docs/installation.md) for isolated builds,
CLI commands and optional native/web components. Version 0.4.0 is a source-installable preview; no package-registry publication is claimed.

## Start here

The standalone historical-mean benchmark runs with Python 3.10+ and no third-party dependencies. It generates synthetic binary order fill sequences, uses only the historical prefix for prediction, and evaluates an untouched suffix.

```bash
python -m src.fillrate_baseline --seed 42 --pairs 100 --orders 80 --horizon 10
python -m unittest discover -s tests -v
```

Metrics: macro-averaged absolute error of held-out fill rates and Brier score of binary order outcomes. Both are lower-is-better. Synthetic results are engineering checks, not evidence of real-world accuracy or improvement over inventory policies.

## Point-in-time CSV benchmark

```bash
python -m src.order_demo --generate /tmp/fillrate-orders.csv --seed 42
python -m src.order_demo --input /tmp/fillrate-orders.csv
```

The point-in-time pipeline validates timestamps and quantities, excludes outcomes not available at the forecast cutoff, freezes historical pair features and records scoring coverage. Pending and cold-start outcomes are counted separately. See [data contract](docs/data-contract.md) for schema and limitations.

## Daily demand history (research preview)

Validate and summarize a local warehouse/SKU demand CSV without filling missing days or treating sales as actual demand. See the [daily demand history contract](docs/demand-history.md) for the synthetic example and CLI.

## Demand forecasting (research preview)

Compare four fixed-origin forecasting baselines using historical demand and a chronological holdout. The [forecasting guide](docs/demand-forecast.md) includes a seasonal synthetic example, evaluation metrics, and future point forecasts.

## Forecast-driven replenishment planning (research preview)

Connect an explicitly selected demand forecast, a usable stock snapshot, confirmed inbound quantity and a user-defined buffer to the exact supplier allocator. The [replenishment planning guide](docs/replenishment-planning.md) includes the aggregate net-requirement calculation and synthetic end-to-end example.

Follow the [end-to-end v0.4.0 walkthrough](docs/forecast-procurement-walkthrough.md) to reproduce the documented output using the installed CLI, local API or dashboard. The example is synthetic and does not establish daily stock availability or operational savings.

## Multi-supplier procurement (research preview)

Allocate a net single-SKU requirement across capacity- and deadline-constrained suppliers, accounting for unit prices, fixed order fees and unmet demand. See the [procurement guide](docs/procurement.md) for the exact bounded optimizer and synthetic demo.

## Inventory simulation (Python + Rust)

See [inventory simulator](docs/inventory-simulator.md) for the synthetic inventory model, optional Gymnasium adapter, Rust batch settlement kernel, cross-language validation and limitations. The Python core is executable without extra packages; the native and Gymnasium checks require their toolchains.

## Multi-period inventory schedules (development preview)

Replay daily demand, dated initial receipts and orders with different lead times.
See the [deterministic schedule guide](docs/multi-period-inventory.md) for the
synthetic example, accounting contract and Python interface.

## Stochastic inventory scenarios (development preview)

Generate reproducible daily demand and supplier lead-time scenarios using
weighted discrete distributions. See the [stochastic inventory guide](docs/stochastic-inventory.md)
for matched-scenario replay and online policy timing.

## Budget-constrained multi-SKU scenarios (development preview)

Simulate synchronized stochastic inventory across multiple SKUs with shared
daily and episode purchasing caps. See the [multi-SKU guide](docs/multi-sku-inventory.md)
for budget accounting, validation and the online policy interface.

## Budget-aware policy comparison (development preview)

Compare no-order, order-up-to and shortage-priority inventory heuristics on
matched stochastic SKU scenarios. See the [policy baseline guide](docs/budget-policy-baselines.md).
The optional [budget-aware DQN/PPO trainer](docs/budget-rl.md) uses the same simulator,
shared purchasing constraints and held-out baseline scenarios. The [multi-seed benchmark](docs/budget-rl.md#repeatable-multi-seed-benchmark)
compares both learned policies over repeated training runs on fixed test scenarios.
The local [dashboard](docs/dashboard.md#budget-policy-comparison-development-preview) runs the fixed policies and visualizes individual saved DQN/PPO reports and multi-seed benchmark summaries.
A manual [fixed research study](docs/budget-rl.md#fixed-research-study-30-day-synthetic-scenario) provides bounded CPU profiles on a longer three-SKU scenario. See the [measured budget study results](docs/budget-study-results.md).

## Benchmark the native kernel

Use the [native benchmark](docs/native-benchmark.md) to compare Python
and the Rust batch interface on identical inputs with exact numerical parity.
Results include measured latency and throughput; no speedup is assumed.

## Train and evaluate DQN / PPO

See [training documentation](docs/training.md) for seeded SB3 training, matched-scenario baseline comparisons, checkpoint export and evaluation metrics. Run `python -m src.policy_eval` for the dependency-free baseline comparison.

## Service-constrained inventory target search

Use the [policy optimization guide](docs/policy-optimization.md) to search a grid
of order-up-to targets on matched tuning episodes, then evaluate the selected
target on separate held-out seeds. Run `python -m src.policy_optimization --help`.

### Measured Python vs. Rust optimization performance

On a four-logical-CPU Linux CI runner, the large synthetic target search took
**1.39 s in Python versus 0.40 s in Rust (two workers)**, a 3.45× median latency
ratio, with exact full-report parity. Adding more threads did not consistently
improve performance. Results are workload- and machine-specific, not real-world
inventory accuracy or guaranteed speedup.

![Measured optimization benchmark](docs/benchmarks/2026-12-22-optimization/scaling.svg)

See the [benchmark methodology, latency table and raw samples](docs/optimization-benchmark.md).

## Multi-SKU inventory planning

Run a reproducible three-SKU allocation example without external dependencies:

```bash
python -m src.portfolio_optimization --demo
```

The solver jointly selects order-up-to targets subject to SKU-specific service
floors and a shared weighted target-position budget. It separately evaluates
the selected allocation on held-out seeds. This is not a hard physical stock
limit or a production purchasing recommendation.

Use the **Multi-SKU planning** dashboard workspace, the
`POST /api/v1/portfolio-optimize` endpoint, or the CSV CLI:

```bash
python -m src.portfolio_csv --input examples/portfolio.csv --capacity 75 --episodes 40 --format csv > allocation.csv
```

The bundled [synthetic CSV](examples/portfolio.csv) reproduces the three-SKU demo. See the [portfolio guide](docs/portfolio-optimization.md) for the input schema and interpretation.
Portfolio results are not stored in experiment history.

## Multi-warehouse inventory planning

Allocate item-level replenishment targets across multiple warehouses, enforcing
both local planning budgets and a shared network budget.

```bash
python -m src.network_optimization --demo
# Installed wheel: sc-network --demo
```

Use the **Warehouse network** dashboard workspace or `POST /api/v1/network-optimize`
for interactive configuration and allocation reports.

See the [multi-warehouse guide](docs/multi-warehouse-optimization.md) for the JSON
interface, reproducible example and limitations. Transfers and network-correlated
supply or demand are not modeled by this allocator.

For a worked example that connects planning targets to a separate synthetic
stock snapshot, see the [warehouse planning walkthrough](docs/warehouse-planning-walkthrough.md).

## Two-echelon replenishment planning

Model one upstream supplier, a shared central depot and multiple retailers
with fixed transit times, competing replenishment requests and service floors.

```bash
python -m src.echelon_planning --demo
# Installed wheel: sc-echelon --demo
```

See the [two-echelon guide](docs/echelon-planning.md) for assumptions, input
schema and tuning/held-out evaluation. The local dashboard also exposes this
search in its **Two-echelon planning** workspace.

### Supplier disruption stress test

Evaluate a fixed central target against a temporary supplier order-capacity
reduction with matched synthetic demand, per-period service and recovery-phase
metrics, and paired changes in cost and lost sales.

```bash
python -m src.echelon_disruption --demo
# Installed wheel: sc-echelon-disruption --demo
```

See [supplier disruption scenarios](docs/echelon-disruption.md) for the
input schema, reproducible comparison and limitations. The dashboard also
provides a **Supplier disruption planning** workspace for interactive comparisons.

### Recovery policy optimization

Search temporary depot-target buffers after supplier capacity resumes, using
separate tuning and held-out demand blocks. The fixed-policy baseline is
always included; selection minimizes tuning cost subject to retailer floors.

```bash
python -m src.recovery_optimization --demo
# Installed wheel: sc-recovery --demo
```

See [recovery optimization](docs/recovery-optimization.md) for the model and
comparison methodology. Use the **Recovery optimization** dashboard
workspace to explore the candidate grid and held-out comparison.

## Architecture

```mermaid
flowchart LR
    UI["React / TypeScript dashboard"] --> API["FastAPI (local)"]
    CLI["Python CLI / CSV inputs"] --> Core["Python synthetic simulator"]
    API --> Core
    Core --> Optim["Single-SKU and multi-SKU target search"]
    Core --> Risk["Risk analysis / RL evaluation"]
    Risk --> Rust["Optional Rust replay"]
    Risk --> DB["SQLite experiment registry"]
    Risk --> Report["C# CSV risk report"]
    Optim --> Export["JSON / portfolio CSV"]
```

The Rust backend supports measured native replay and single-SKU target
search; multi-SKU allocation is Python-only. The diagram shows the local
application's data flow, not a distributed production service.

## Inter-warehouse stock transfers

Redistribute surplus stock directly to deficit locations while minimizing
shipping costs and remaining target-shortage penalties.

```bash
python -m src.stock_transfers --demo
# Installed wheel: sc-transfers --demo
```

Use the **Stock transfers** dashboard workspace or `POST /api/v1/stock-transfers`
to explore recommended shipment lanes and compare modeled costs.

See the [stock transfer guide](docs/stock-transfers.md) for the JSON schema,
optimization method and one-period, single-SKU model limits.

## Correlated supplier disruption stress test

Compare fixed multi-SKU targets under independent versus shared supplier
arrival signals while preserving marginal fill probabilities and matching
demand streams. The report measures combined tail cost and simultaneous
service-floor misses; this is a synthetic dependence sensitivity analysis,
not a calibrated supplier forecast. Run:

```bash
python -m src.correlated_risk --demo
```

See [correlated supplier risk](docs/correlated-supplier-risk.md) for the model,
paired statistics and reproducible example.

## Monte Carlo supplier risk

Run `python -m src.risk_analysis` to compare fixed inventory policies under
nominal, supplier-disruption, demand-surge and combined stress scenarios.
See [risk analysis](docs/risk-analysis.md) for tail cost, service-risk metrics,
paired bootstrap intervals and reproducible synthetic results.
The [parallel Rust replay backend](docs/native-replay.md) is optional and
uses identical seeded scenario traces, with selectable worker count and
full-report parity checks against Python.

## Store and compare experiments (SQL / SQLite)

Use the [experiment registry](docs/experiment-registry.md) to save Monte Carlo
or training reports, list reproducible run records and compare policy metrics.

```bash
python -m src.risk_analysis > risk.json
python -m src.experiment_registry --db experiments.sqlite3 import risk.json
python -m src.experiment_registry --db experiments.sqlite3 list
```

## Multi-seed RL experiments

Compare DQN and PPO trained independently with multiple seeds on identical
held-out synthetic scenarios. See [training instructions](docs/training.md)
for dependencies and interpretation.

```bash
python -m src.multi_seed --output-dir runs/multi-seed --train-seeds 11 22 33 44 55 --timesteps 10000 --episodes 20
```

The runner saves each checkpoint and evaluation report, plus an aggregate
`summary.json`. Negative cost differences versus the order-up-to baseline
represent lower costs. Reported standard deviations measure training-run
variability, not statistical confidence or real-world effectiveness.

## Reproduce the research study

Run a bounded CPU study locally or manually dispatch **Reproducible RL research
study** under GitHub Actions. The preview uses four model trainings; the
research profile uses ten at a larger fixed budget. See the
[study instructions](docs/research-study.md) for commands, outputs and limitations.

The [verified December 2026 benchmarks](docs/benchmark-results.md) compare
14 independently trained models across two budgets and five stress scenarios.
The buffered heuristic outperformed both learned policies on fill rate and
mean cost across the five research-profile scenarios; these are synthetic
results, not evidence of real-world superiority.

The [checkpoint selection study](docs/checkpoint-selection-study.md) compares
last and validation-selected DQN/PPO checkpoints across five matched training
seeds. Selection improved DQN in this synthetic experiment, but the buffered
heuristic remains the stronger reference policy.
The [observation normalization preview](docs/normalization-preview.md) reports
mixed DQN results and promising PPO results at a small training budget;
larger runs remain pending.

## Local REST API

Start the [FastAPI service](docs/api.md) to run synthetic simulations and
query saved experiments through HTTP and interactive OpenAPI documentation.

```bash
python -m pip install -r requirements-api.txt
python -m uvicorn src.api:app_from_env --factory --host 127.0.0.1 --port 8000
```

The API is intended for trusted local development; it has no authentication
and must not be exposed directly to the internet.

## Interactive web dashboard (TypeScript / React)

Use the [dashboard quickstart](docs/dashboard.md) to configure and launch
synthetic simulations, compare policy performance across scenarios, inspect
saved experiments and export results. It uses the existing local FastAPI
service and SQLite registry rather than embedded mock data.

## Export risk analysis to CSV (.NET / C#)

The [C# risk report consumer](docs/dotnet-report.md) converts Monte Carlo JSON
to CSV and can enforce a service-risk threshold in .NET-based workflows.

```bash
python -m src.risk_analysis > risk.json
dotnet run --project dotnet/RiskReport/RiskReport.csproj -- risk.json
```

## Repository layout

- `src/fillrate_baseline.py` — reproducible synthetic benchmark.
- `src/order_data.py` — strict CSV ingestion and point-in-time pair features.
- `src/order_demo.py` — deterministic synthetic data generation and evaluation CLI.
- `src/inventory.py` — delayed inventory dynamics, costs and reference settlement.
- `src/gym_inventory.py` — optional Gymnasium adapter.
- `src/rust_bridge.py` and `rust/inventory-kernel/` — batch native settlement interface.
- `src/benchmark_kernel.py` — reproducible end-to-end native benchmark.
- `src/native_replay.py` and `src/benchmark_replay.py` — parallel episode replay and report-level performance comparisons.
- `src/policy_eval.py` — matched-seed baseline and learned-policy evaluation.
- `src/train_rl.py` — SB3 DQN/PPO model training and checkpoint/metric export.
- `src/multi_seed.py` — multi-seed training benchmark and matched baseline summaries.
- `src/research_study.py` — end-to-end training and stress study with JSON/CSV artifacts.
- `src/risk_analysis.py` — Monte Carlo stress testing and paired risk metrics.
- `src/learned_stress.py` — fixed-checkpoint DQN/PPO stress evaluation and dashboard-compatible risk reports.
- `src/experiment_registry.py` and `src/schema.sql` — transactional experiment persistence and policy queries.
- `src/policy_optimization.py` — service-constrained target search.
- `src/portfolio_optimization.py` and `src/portfolio_csv.py` — multi-SKU planning and CSV interchange.
- `src/demand_history.py`, `src/demand_forecast.py` — validated daily demand and chronological forecast comparisons.
- `src/procurement.py`, `src/replenishment_planning.py` — bounded supplier allocation and aggregate forecast-driven netting.
- `src/api.py` — local FastAPI simulation and experiment interface.
- `dashboard/` — TypeScript/React analytics UI and browser integration tests.
- `compose.yaml` and `docker/` — local container deployment and reverse proxy.
- `dotnet/RiskReport/` — C# report exporter and service-risk gate.
- `tests/` — correctness, leakage, inventory and integration tests.
- `docs/research-audit.md` — methodological limitations and reproducibility.

## Roadmap

- [x] Establish an executable synthetic forecasting baseline
- [x] Implement initial timestamp-safe data preparation and pair feature generation for final-outcome CSVs
- [x] Define initial synthetic inventory dynamics, discrete action space and cost model
- [x] Validate optional Gymnasium and native Rust integration in CI
- [ ] Calibrate inventory dynamics and cost assumptions against authorized data
- [x] Implement DQN and PPO training and matched-scenario evaluation harness
- [x] Validate training smoke tests in CI
- [x] Implement multi-seed learned-policy benchmark runner
- [x] Implement on-demand reproducible training and stress study workflow
- [x] Run and analyze a five-seed-per-algorithm research profile
- [x] Compare heuristic policies under matched stress scenarios with paired uncertainty estimates
- [x] Implement trained-policy stress evaluation and report visualization
- [x] Run research-profile trained-policy robustness experiments
- [x] Diagnose learned-policy instability with matched validation checkpoints
- [ ] Measure observation normalization and evaluate further improvements on fresh held-out scenarios
- [x] Establish automated CI
- [x] Validate the .NET report consumer in CI
- [x] Validate native settlement benchmark in CI and measure release-build performance
- [x] Validate parallel native Monte Carlo replay in CI
- [x] Validate SQLite registry with real risk and training reports in CI
- [x] Validate HTTP endpoints and native API integration in CI
- [x] Validate the React dashboard build and browser workflow in CI
- [x] Validate Docker Compose deployment, native execution and data persistence in CI
- [x] Implement service-constrained target optimization and measure native performance
- [x] Implement multi-SKU target allocation, local API, dashboard and CSV workflow
- [x] Compare independent and correlated supplier interruptions in matched synthetic scenarios
- [x] Implement warehouse-network allocation and direct single-SKU transfer recommendations
- [x] Implement two-echelon planning, supplier disruption comparison and temporary recovery policy search
- [x] Expose the network, transfer, echelon, disruption and recovery workflows in the local API and dashboard
- [x] Validate and summarize daily demand history; evaluate four fixed-origin forecasting baselines
- [x] Implement exact single-SKU multi-supplier procurement and aggregate forecast-driven replenishment
- [x] Expose forecast, procurement and integrated planning in the local API and dashboard
- [ ] Calibrate demand, costs, service floors and supplier dependencies using authorized data
- [ ] Study multi-SKU transfers with shared lane capacity and nonzero transit times
- [ ] Gather reproducibility reports and practical feedback

See the [public release plan](docs/public-release-plan.md) for the target use case, contributor experience and publication boundary.

## Data and confidentiality

All example experiments use generated synthetic inputs. Do not commit credentials, proprietary datasets, checkpoints, or experiment outputs containing sensitive information. Use only data that you are authorized to process. See the [project roadmap](docs/public-release-plan.md).

See [contribution guidance](CONTRIBUTING.md), [security boundaries](SECURITY.md), and the [release review checklist](docs/release-review.md).

## License

The project source is provided under the [MIT License](LICENSE). Third-party dependencies retain their respective licenses. See the [release notes](CHANGELOG.md) for version details and limitations.
