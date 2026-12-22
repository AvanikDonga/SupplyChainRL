# Inventory optimization performance benchmark

Compare the complete service-constrained target search on Python and the Rust
replay backend using identical synthetic workloads. From the repository root:

```bash
cargo build --release --manifest-path rust/inventory-kernel/Cargo.toml
python -m src.benchmark_optimization --kernel rust/inventory-kernel/target/release/inventory-kernel --repeats 3 --workers 2 4 8
```

On Windows use the executable ending in `.exe`. Only run a trusted local kernel.
To run a shorter benchmark, pass `--profiles small --repeats 1 --workers 2`.

| Profile | Candidate targets | Episodes per evaluation | Horizon | Lead time |
| --- | ---: | ---: | ---: | ---: |
| Small | 6 | 20 | 30 | 2 |
| Medium | 16 | 100 | 60 | 3 |
| Large | 26 | 200 | 90 | 3 |

Each candidate uses the same tuning seeds. Only the selected candidate receives
held-out evaluation. Medium and large workloads include supplier disruption and
greater maximum demand. The report includes the full configuration, target grid,
seed settings and number of episode steps actually simulated.

One untimed search warms each backend. Measurement order rotates between repeats.
The timer covers Python random trace generation, native subprocess creation and
transport, simulation, risk aggregation, policy selection and held-out evaluation.
Every measured report must exactly match the reference (except backend and worker
metadata) before timing results are accepted.

The JSON contains raw nanosecond samples, median latency, and the ratio
Python median / backend median. Values greater than 1 mean the measured backend
was faster; values below 1 mean it was slower. Environment metadata records OS,
architecture, Python version and logical CPU count, without hostname or local paths.
The CI validation workflow uploads its measured report as part of the
`native-benchmark` artifact; no timing thresholds are used as correctness gates.

Parallel Rust only distributes episodes within a candidate, not the target grid.
Python trace generation, IPC and short-lived process startup can dominate latency.
These are synthetic end-to-end measurements on the specified machine, not an
isolated kernel comparison or a guarantee of commercial inventory performance.
