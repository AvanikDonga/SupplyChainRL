# Native settlement benchmark

The Rust executable provides a batch interface for integer inventory settlement.
The benchmark uses seeded input rows, checks exact equality against the Python
reference on every warmup and measured run, alternates implementation order
and reports raw measurements, median latency and throughput.

From the repository root, with Rust stable and Python 3.10+:

```bash
cargo build --release --manifest-path rust/inventory-kernel/Cargo.toml
python -m src.benchmark_kernel --kernel rust/inventory-kernel/target/release/inventory-kernel --rows 20000 --repeats 5
```

On Windows, use the executable with the .exe suffix.

The timing includes Python-side input validation, serialization, Rust process
startup, native computation, parsing and output validation. The Python result
objects are also constructed inside the timed call; the equality check and
generation of the common inputs are outside both timings.
This measures end-to-end latency of the existing subprocess interface. It
does not isolate native computation, benchmark RL training or imply that Rust
is necessarily faster at this batch size. Repeat on your hardware before
choosing an implementation. CI checks numerical parity and report validity;
there is intentionally no timing threshold on shared CI runners.

The JSON time ratio is Python median duration divided by Rust batch duration:
values above one indicate the native interface was faster on that run, and
values below one indicate Python was faster.
