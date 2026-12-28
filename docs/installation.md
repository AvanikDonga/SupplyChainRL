# Install and use the Python toolkit

The SupplyChainRL preview can be installed from a source checkout.
It is not yet published on PyPI or any public package registry.

## Core installation

Requires Python 3.10 or newer. From the repository root:

```bash
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install .
```

Core simulation, forecasting, risk analysis and SQLite report storage
have no third-party runtime dependencies.

```bash
sc-fillrate --seed 42 --pairs 100 --orders 80 --horizon 10
sc-policy --episodes 20
sc-portfolio --demo
sc-portfolio-csv --help
sc-risk --episodes 20 > risk.json
sc-registry --db experiments.sqlite3 import risk.json
sc-registry --db experiments.sqlite3 list
```

Use a writable directory, preferably outside the checkout, for generated
reports or databases. The installed library namespace is
`rl_supply_chain`, for example:

```python
from rl_supply_chain.inventory import Config
from rl_supply_chain.policy_eval import baseline_policies, compare

config = Config()
results = compare(config, baseline_policies(config), range(100, 120))
for policy, stats in results.items():
    print(policy, stats["unit_fill_rate"], stats["mean_cost_cents"])
```

The costs and demand are simulated, not calibrated real-world quantities.

## Network planning examples

After installing the core package, run these deterministic demonstrations
from a writable directory (no API server, Rust toolchain or GPU required):

```bash
sc-network --demo > network-report.json
sc-transfers --demo > transfer-report.json
sc-echelon --demo > echelon-report.json
sc-echelon-disruption --demo > disruption-report.json
sc-recovery --demo > recovery-report.json
```

The [warehouse planning walkthrough](warehouse-planning-walkthrough.md)
uses a separate small transfer fixture included in the source checkout.
The Python wheel contains only the Python package, not the example files,
dashboard or native/managed tools. All reports use synthetic scenarios;
results do not guarantee operational service or savings.

## Forecast-driven replenishment examples

From the source checkout after installing the package:

```bash
sc-demand-history --input examples/demand-seasonal.csv
sc-demand-forecast --input examples/demand-seasonal.csv
sc-procurement --demo
sc-inventory-schedule --input examples/multi-period-inventory.json
sc-inventory-stochastic --input examples/stochastic-inventory.json
sc-inventory-multi-sku --input examples/multi-sku-inventory.json
sc-inventory-baselines --input examples/budget-policy-comparison.json
sc-inventory-train --help  # training itself requires the training extra
sc-inventory-benchmark --help
sc-inventory-study --profile preview --plan-only
sc-replenishment --history examples/demand-seasonal.csv --input examples/replenishment.json
```

The [forecast-to-procurement walkthrough](forecast-procurement-walkthrough.md)
shows exact synthetic results and equivalent local API and dashboard usage.
The wheel does not bundle the source-checkout examples.

## Optional features

| Install command (from checkout) | Function |
| --- | --- |
| `python -m pip install ".[gym]"` | Gymnasium inventory adapter |
| `python -m pip install ".[training]"` | SB3 DQN/PPO training and research study |
| `python -m pip install ".[api]"` | Local FastAPI server |

Install a suitable CPU/GPU PyTorch distribution before the training extra
if a specific build is required. See [training](training.md). For an installed
API use `python -m uvicorn rl_supply_chain.api:app_from_env --factory --host 127.0.0.1 --port 8000`.
The server is local-only, without authentication.

The Rust binary, C# reporter, dashboard and Docker files are separate
source components, not bundled in the wheel. See their respective guides.
Source-checkout commands such as `python -m src.risk_analysis` remain available;
use `python -m rl_supply_chain.risk_analysis` with the installed package.

## Build and verify a wheel

```bash
python -m pip install build
python -m build
```

Build output is in dist/. CI installs the resulting wheel into a clean
environment and exercises the CLI and SQLite schema from an unrelated
working directory. Version 0.4.0 is an early source preview. It does not promise stable APIs;
package registry publication is not included.
