-- Version 1 schema for immutable experiment provenance and normalized metrics.
CREATE TABLE runs (
    run_id TEXT PRIMARY KEY CHECK(length(run_id) = 64),
    kind TEXT NOT NULL CHECK(kind IN ('risk', 'training')),
    backend TEXT NOT NULL,
    algorithm TEXT,
    episode_count INTEGER NOT NULL CHECK(episode_count > 0),
    imported_at TEXT NOT NULL,
    report_json TEXT NOT NULL
);

CREATE TABLE policy_metrics (
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    scenario TEXT NOT NULL,
    policy TEXT NOT NULL,
    mean_cost_cents REAL NOT NULL CHECK(mean_cost_cents >= 0),
    p95_cost_cents REAL CHECK(p95_cost_cents >= 0),
    worst_tail_cost_cents REAL CHECK(worst_tail_cost_cents >= 0),
    unit_fill_rate REAL CHECK(unit_fill_rate BETWEEN 0 AND 1),
    service_failure_probability REAL CHECK(service_failure_probability BETWEEN 0 AND 1),
    service_eligible_episodes INTEGER CHECK(service_eligible_episodes >= 0),
    total_lost_units INTEGER NOT NULL CHECK(total_lost_units >= 0),
    PRIMARY KEY (run_id, scenario, policy)
);

CREATE INDEX policy_metrics_run_cost_idx
ON policy_metrics(run_id, scenario, mean_cost_cents, policy);

PRAGMA user_version = 1;
