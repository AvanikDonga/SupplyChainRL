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

## Measured results — 2026-12-22

The [CI validation run](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/50998323848) measured
these results on Linux x86_64, Python 3.12.16 and four logical CPUs. The tested
PR head was `ce8d78463c269a62d259a55fa784df9a48c250e6`; CI checked out the
integration commit `2a0cae09160261d64a9662dba3fec00511bbf364`.
There was one warmup and three measured runs per configuration. All 45 measured
searches matched the Python reference report exactly (apart from execution metadata).

Median end-to-end latency (milliseconds; lower is better):

| Workload | Episode steps | Python | Rust 1 | Rust 2 | Rust 4 | Rust 8 | Best ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Small | 4,200 | 12.87 | 9.75 | 9.76 | 10.61 | 10.98 | 1.32× |
| Medium | 102,000 | 292.47 | 100.18 | 99.60 | 101.23 | 103.03 | 2.94× |
| Large | 486,000 | 1391.56 | 409.27 | 403.34 | 405.33 | 407.30 | 3.45× |

![Measured optimizer latency ratios](benchmarks/2026-12-22-optimization/scaling.svg)

The fastest configuration was serial Rust for small (9.75 ms), and two Rust
workers for medium (99.60 ms) and large (403.34 ms). The large profile took
1.39 s in Python and 0.40 s with two Rust workers, a 3.45× ratio of medians.
Serial Rust already achieved 3.40× on the large profile; adding workers
provided little extra improvement on this runner, and eight workers were
slightly slower than two. IPC, Python trace generation and process startup
may limit scaling. The small-profile serial/2-worker difference is negligible.
These three-repeat shared-runner measurements are not confidence intervals or
universal speed guarantees.

[Raw JSON samples](benchmarks/2026-12-22-optimization/results.json) ·
[CI measurement log](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/50998323848/job/157445077747).
Regenerate the chart from the archived report:

```bash
python -m scripts.render_optimization_benchmark docs/benchmarks/2026-12-22-optimization/results.json docs/benchmarks/2026-12-22-optimization/scaling.svg
```
