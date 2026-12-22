# Service-constrained inventory target search

The dependency-free optimizer compares an explicit grid of order-up-to targets
using the existing single-SKU synthetic inventory simulator. It selects the
lowest mean simulated cost among candidates that meet the **aggregate** fill-rate
target on the tuning episodes. Ties favor the smaller target.

Run from the repository root:

```bash
python -m src.policy_optimization --target-min 0 --target-max 50 --target-step 2 \
  --episodes 100 --service-target 0.95 --tuning-seed 300000 --test-seed 400000
```

After installing the package from source, the equivalent command is
`sc-optimize` with the same arguments.

Change demand, supplier reliability and costs with, for example,
`--max-demand 12 --supplier-fill-prob 0.6 --lead-time 3 --shortage 100`.
All simulator parameters are listed by `--help`. Costs are synthetic integer
cents; this is not a calibrated commercial model.

Every candidate is evaluated on the same tuning seed range; the selected target
alone is evaluated on a separate nonoverlapping test seed range. The JSON report
includes candidate risk metrics, the selected tuning result and held-out metrics.
An infeasible grid returns null for both selection and held-out results; zero
observed demand also does not establish feasibility. A held-out service failure
is reported directly, not used to choose another candidate.

Aggregate fill rate is the fraction of all demanded units served. It is different
from service failure probability, the fraction of demand-positive episodes
whose fill rate falls below the service target. If no episodes have demand,
service failure probability is null. The optimizer searches only the supplied discrete
grid, has bounded workloads and does not guarantee optimality outside that grid,
future service performance, or savings in a real business. Do not reuse held-out
seeds for tuning after seeing their results. These are synthetic experiments.


## Cost–service Pareto frontier

The `pareto_frontier_tuning` array contains candidates for which no other
tuning candidate is at least as good on both objectives (lower mean cost,
higher aggregate fill) and strictly better on at least one. It is sorted by
ascending mean cost, descending fill and ascending target for exact ties.
Distinct targets with equal objective pairs are retained. Undefined fill
rates are excluded; a no-demand search has an empty frontier.

The frontier uses all tuning candidates, not only those meeting the requested
service target. It helps visualize the empirical trade-off on the supplied
grid; it does not change the existing minimum-cost selection rule. A selected
target can be dominated by another target with equal cost and higher fill
when the selection tie-break favors a smaller target. Only the selected target
is assessed on held-out episodes. The empirical frontier is not an
out-of-sample guarantee, and it does not optimize per-episode service risk.

## Optional parallel Rust replay

The default optimizer uses Python. To use the existing native inventory engine:

```bash
cargo build --release --manifest-path rust/inventory-kernel/Cargo.toml
python -m src.policy_optimization --target-min 0 --target-max 50 --target-step 2 \
  --episodes 100 --kernel rust/inventory-kernel/target/release/inventory-kernel --workers 4
```

On Windows, append `.exe` to the executable path. The kernel must be a trusted
local executable. The workers setting supports 1–64 and requires a kernel
when greater than one. The report records `backend` and `workers`; all policy
metrics, tuning and held-out selection rules remain unchanged. Python produces
the same seeded traces for the native engine, which evaluates independent episodes
in parallel within a candidate. Large episode sets are split to satisfy the
native protocol limit and aggregated across all episodes. Native errors fail the
search instead of silently falling back to Python.

Process startup and trace generation have overhead; actual speed depends on
scenario size and machine. The native backend is not claimed to be faster
without a measured benchmark. This switch is available in the CLI and Python
function, not the HTTP API or dashboard.
