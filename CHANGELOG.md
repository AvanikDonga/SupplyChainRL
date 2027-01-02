# Changelog

## 0.4.0 — forecast-driven replenishment and budget-constrained inventory preview

### Features

- Validate contiguous daily warehouse/SKU demand history from CSV and report descriptive statistics without imputing missing days.
- Compare historical mean, moving average, exponential smoothing and seasonal naive models using a chronological fixed-origin holdout; refit on all observations for unscored future point forecasts.
- Optimize exact single-SKU procurement allocation across eligible suppliers with integer capacities, deterministic lead times, unit prices, fixed order fees and explicit unmet-demand penalties.
- Connect an explicitly selected forecast model to aggregate inventory netting and supplier allocation, including usable on-hand stock, confirmed inbound quantity and a user-chosen buffer.
- Run the new workflows through installed CLI commands, bounded local REST endpoints and interactive dashboard workspaces with exact JSON exports.
- Reproduce the complete synthetic forecast-to-procurement workflow with checked fixtures and installed-package smoke tests.
- Replay deterministic daily single-SKU inventory with dated receipts and variable order lead times; sample reproducible stochastic demand and lead-time scenarios.
- Simulate joint multi-SKU purchasing under exact daily and episode purchasing caps, including fixed fees and atomic action validation.
- Compare eight classical budget-aware policies with matched scenarios and per-SKU service metrics. The five additional allocation baselines are opt-in; existing defaults are preserved.
- Train and reload optional budget-aware DQN, PPO and Maskable PPO policies with bounded action catalogs, disjoint scenario seed pools and matched held-out comparisons. Inspect the three default classical policies and schema-v1 DQN/PPO training and multi-seed benchmark reports in the local dashboard; inspect Maskable PPO and newer policy-study outputs as JSON.
- Reproduce archived synthetic budget research, including prespecified robustness comparisons with eight policies, seven profiles and disjoint validation/final-test pools. The completed adaptive study replayed 4,368 episodes and 131,040 decisions with no purchasing-cap breaches. See the [measured study results](docs/budget-study-results.md).

### Limitations

- Daily demand must be observed, not inferred from stockout-censored sales. Holdout metrics do not independently validate models selected after viewing those same metrics. No statistical uncertainty interval or automatic model selection is provided.
- The net requirement is an aggregate target across the forecast horizon. Existing confirmed receipts are assumed by horizon end; the plan does not guarantee stock availability on each day. The buffer is user-defined, not calibrated safety stock.
- Procurement uses one SKU, one delivery deadline, integer quantities and deterministic supplier capacities and lead times. Unmet units can be optimal under the configured penalty; recommendations are not executed orders.
- The API remains unauthenticated and intended for trusted local research use. Forecast, procurement and replenishment reports do not persist to the registry. Synthetic costs are modeled values, not realized business savings.
- Stochastic inventory scenarios use independent synthetic demand and lead-time draws, full deliveries and lost sales. Shared caps cover purchase spend, not holding or shortage costs. This is not a calibrated supplier or cash-flow model.
- Classical allocation heuristics are not optimality or service guarantees. Learned policies use bounded action catalogs and optional feasibility projection or representative masks; neither training nor the descriptive robustness comparisons establish statistical superiority, real-world savings or operational readiness. The adaptive heuristic is optional and the default is unchanged.

## 0.3.0 — network planning preview

### Features

- Compare independent and correlated supplier interruptions using matched synthetic demand episodes.
- Optimize location-SKU replenishment targets under local warehouse budgets and a shared weighted network budget.
- Recommend direct single-SKU stock transfers subject to lane limits and transfer versus shortage costs.
- Simulate two-echelon replenishment with separate depot and retailer lead times, and evaluate depot targets against retailer service floors.
- Compare a fixed replenishment strategy with temporary supplier purchase restrictions using matched episodes, period-level results and retailer service summaries.
- Search temporary recovery buffer sizes on tuning episodes and evaluate the selected policy on independent held-out episodes.
- Configure network allocation, transfers, two-echelon planning, disruption comparison and recovery optimization in the local dashboard and REST API; export complete JSON reports.
- Follow a reproducible warehouse planning walkthrough with a checked synthetic transfer fixture and an independent recovery example.

### Limitations

- Models use synthetic demand and costs. No business savings, operational service guarantees or forecast accuracy are implied.
- Target-position budgets are not physical storage limits. Transfer recommendations do not execute shipments, model multi-hop routing or optimize multiple SKUs jointly.
- Two-echelon search holds downstream targets fixed. Recovery search uses bounded, temporary depot buffer policies, not a general adaptive controller.
- The unauthenticated API remains a local research service. The dashboard planning reports are not persisted to the experiment registry.

## 0.2.0 — inventory planning preview

### Features

- Service-constrained single-SKU inventory target optimization with separate tuning and held-out evaluation.
- Optional native Rust target-search replay with exact Python parity and reproducible performance measurements.
- Interactive inventory and multi-SKU planning workspaces in the local dashboard.
- Multi-SKU allocation under a weighted target-position budget with individual service floors.
- Bounded JSON/CSV scenario inputs, local REST endpoints and portfolio allocation exports.
- Source-installable portfolio CLI commands and expanded integration tests.

### Limitations

- Synthetic independent SKU scenarios only; shared weighted target positions are not physical warehouse capacity.
- Multi-SKU search uses Python. Held-out evaluation does not guarantee future service.
- Research preview, local unauthenticated API; no production deployment or package-registry publication.


## 0.1.0 — initial preview

### Features

- Synthetic supplier fill-rate forecasting and point-in-time CSV evaluation.
- Inventory simulation, heuristic policy comparison and DQN/PPO training.
- Monte Carlo stress testing with seeded scenarios, tail-cost and service metrics.
- Optional Rust native settlement and replay backends; SQLite experiment registry.
- Local FastAPI service, TypeScript/React dashboard, C# report exporter and Docker Compose deployment.
- Reproducible benchmark configurations and archived synthetic aggregate results.

### Known limitations

- Research preview; no real-world calibration or production purchasing support.
- The buffered heuristic outperformed the learned policies across the reported research-profile stress scenarios. No claim of operational superiority.
- The API is unauthenticated and intended for trusted local use only.
- Optional integrations require their corresponding dependencies and toolchains.
- Install from source; no package registry publication is implied.

The release candidate should pass the validation workflow in its distribution repository before a public tag is created.
