# Changelog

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
