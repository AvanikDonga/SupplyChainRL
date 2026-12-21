# Build the dependency-free Rust kernel using the same Debian ABI as runtime.
FROM rust:1.90-bookworm AS kernel
WORKDIR /build
COPY rust/inventory-kernel/Cargo.toml ./
COPY rust/inventory-kernel/src ./src
RUN cargo build --release

FROM python:3.12-slim-bookworm AS api
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RL_EXPERIMENT_DB=/data/experiments.sqlite3 \
    RL_INVENTORY_KERNEL=/usr/local/bin/inventory-kernel

COPY requirements-api.txt ./
RUN pip install --no-cache-dir -r requirements-api.txt \
    && groupadd --gid 10001 lab \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin lab \
    && mkdir -p /data && chown 10001:10001 /data
COPY --from=kernel /build/target/release/inventory-kernel /usr/local/bin/inventory-kernel
COPY src ./src
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "src.api:app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
