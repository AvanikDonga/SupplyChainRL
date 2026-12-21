"""Store immutable risk/training reports and query normalized SQLite metrics."""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
from statistics import mean

SCHEMA_VERSION = 1
SCHEMA = Path(__file__).resolve().with_name("schema.sql")
MAX_SQL_INTEGER = 2**63 - 1


class RegistryNotFound(ValueError):
    """Requested run or scenario does not exist."""


def _object(value, label: str) -> dict:
    if not isinstance(value, dict) or not value:
        raise ValueError(f"{label} must be a nonempty object")
    return value


def _identifier(value) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,127}", value):
        raise ValueError("invalid scenario, policy or backend identifier")
    return value


def _integer(value, label: str, low: int = 0) -> int:
    if type(value) is not int or not low <= value <= MAX_SQL_INTEGER:
        raise ValueError(f"{label} must be a supported integer >= {low}")
    return value


def _number(value, label: str, *, high: float | None = None,
            nullable: bool = False) -> float | None:
    if value is None and nullable:
        return None
    if type(value) not in (int, float):
        raise ValueError(f"{label} must be a finite nonnegative number")
    try:
        converted = float(value)
    except OverflowError as exc:
        raise ValueError(f"{label} outside numeric range") from exc
    if not math.isfinite(converted) or converted < 0 or (high is not None and converted > high):
        raise ValueError(f"{label} outside numeric range")
    return converted


def _normalize(report: dict) -> tuple[str, str, str | None, int, list[tuple]]:
    """Validate metric fields and project both supported report types into rows."""
    report = _object(report, "report")
    if "scenarios" in report and "evaluation" not in report:
        n = _integer(report["episodes_per_scenario_policy"], "episode count", 1)
        backend = _identifier(report.get("backend", "python"))
        rows = []
        for scenario, content in _object(report["scenarios"], "scenarios").items():
            scenario = _identifier(scenario)
            for policy, metric in _object(content["policies"], "policies").items():
                eligible = _integer(metric["service_eligible_episodes"], "eligible episodes")
                fill = _number(metric["aggregate_fill_rate"], "fill rate", high=1, nullable=True)
                failure = _number(metric["service_failure_probability"], "service failure",
                                  high=1, nullable=True)
                if eligible > n or (eligible == 0 and (fill is not None or failure is not None)) \
                        or (eligible > 0 and (fill is None or failure is None)):
                    raise ValueError("inconsistent service metrics")
                rows.append((scenario, _identifier(policy),
                             _number(metric["mean_cost_cents"], "mean cost"),
                             _number(metric["p95_cost_cents"], "p95 cost"),
                             _number(metric["worst_5pct_mean_cost_cents"], "tail cost"),
                             fill, failure, eligible,
                             _integer(metric["total_lost_units"], "lost units")))
        return "risk", backend, None, n, rows

    if "evaluation" in report and "scenarios" not in report:
        algorithm = report["algorithm"]
        if algorithm not in ("dqn", "ppo"):
            raise ValueError("unsupported training algorithm")
        seeds = report["eval_seeds"]
        if (not isinstance(seeds, list) or not seeds
                or any(type(seed) is not int for seed in seeds) or len(set(seeds)) != len(seeds)):
            raise ValueError("unique integer evaluation seeds required")
        n = len(seeds)
        rows = []
        evaluation = _object(report["evaluation"], "evaluation")
        if algorithm not in evaluation:
            raise ValueError("missing learned-policy evaluation")
        for policy, metric in evaluation.items():
            episodes = metric["episodes"]
            if not isinstance(episodes, list) or len(episodes) != n:
                raise ValueError("wrong episode count")
            if [e["seed"] for e in episodes] != seeds:
                raise ValueError("episode seeds differ from declared evaluation seeds")
            costs, demand, served, lost = [], 0, 0, 0
            for e in episodes:
                costs.append(_integer(e["cost_cents"], "episode cost"))
                d = _integer(e["demand"], "demand")
                s = _integer(e["served"], "served")
                l = _integer(e["lost"], "lost")
                if s + l != d:
                    raise ValueError("episode demand conservation failed")
                demand += d
                served += s
                lost += l
            expected_fill = served / demand if demand else None
            mean_cost = _number(metric["mean_cost_cents"], "mean cost")
            fill = _number(metric["unit_fill_rate"], "fill rate", high=1, nullable=True)
            if (mean_cost != float(mean(costs)) or fill != expected_fill
                    or _integer(metric["total_lost_units"], "lost units") != lost):
                raise ValueError("summary does not match training episodes")
            rows.append(("heldout", _identifier(policy), mean_cost, None, None, fill,
                         None, None, _integer(lost, "lost units")))
        return "training", "sb3", algorithm, n, rows

    raise ValueError("expected a risk or training report")


def _connect(path: Path, *, readonly: bool) -> sqlite3.Connection:
    if readonly:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    else:
        db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def _initialize(db: sqlite3.Connection) -> None:
    # Serialize first-time initialization and refuse to overwrite unrelated DBs.
    with db:
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == SCHEMA_VERSION:
            return
        if version != 0 or db.execute(
            "SELECT 1 FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' LIMIT 1"
        ).fetchone():
            raise ValueError("unsupported database schema")
        for statement in SCHEMA.read_text(encoding="utf-8").split(";"):
            if statement.strip():
                db.execute(statement)


def initialize_registry(path: Path) -> None:
    """Create an empty registry or verify its schema before accepting requests."""
    with closing(_connect(path, readonly=False)) as db:
        _initialize(db)


def _require_schema(db: sqlite3.Connection) -> None:
    if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        raise ValueError("unsupported database schema")


def save_report(path: Path, report: dict) -> str:
    """Import transactionally; identical canonical JSON has the same run ID."""
    try:
        kind, backend, algorithm, n, rows = _normalize(report)
        serialized = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("malformed experiment report") from exc
    run_id = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    with closing(_connect(path, readonly=False)) as db:
        _initialize(db)
        with db:
            cursor = db.execute(
                """INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(run_id) DO NOTHING""",
                (run_id, kind, backend, algorithm, n,
                 datetime.now(timezone.utc).isoformat(), serialized))
            if cursor.rowcount:
                db.executemany(
                    "INSERT INTO policy_metrics VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [(run_id, *row) for row in rows])
    return run_id


def list_runs(path: Path, *, kind: str | None = None, limit: int = 100) -> list[dict]:
    if kind not in (None, "risk", "training") or not 1 <= limit <= 1000:
        raise ValueError("invalid kind or limit")
    with closing(_connect(path, readonly=True)) as db:
        _require_schema(db)
        return [dict(row) for row in db.execute(
            """SELECT run_id, kind, backend, algorithm, episode_count, imported_at
               FROM runs WHERE (? IS NULL OR kind = ?)
               ORDER BY imported_at DESC, run_id LIMIT ?""", (kind, kind, limit))]


def load_report(path: Path, run_id: str) -> dict:
    with closing(_connect(path, readonly=True)) as db:
        _require_schema(db)
        row = db.execute("SELECT report_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise RegistryNotFound("run not found")
        return json.loads(row[0])


def policy_metrics(path: Path, run_id: str, *, scenario: str | None = None) -> list[dict]:
    """Compare policies within one run and scenario, sorted by mean episode cost."""
    with closing(_connect(path, readonly=True)) as db:
        _require_schema(db)
        if not db.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone():
            raise RegistryNotFound("run not found")
        rows = [dict(row) for row in db.execute(
            """SELECT scenario, policy, mean_cost_cents, p95_cost_cents, worst_tail_cost_cents,
                      unit_fill_rate, service_failure_probability, service_eligible_episodes,
                      total_lost_units FROM policy_metrics
               WHERE run_id = ? AND (? IS NULL OR scenario = ?)
               ORDER BY scenario, mean_cost_cents, policy""", (run_id, scenario, scenario))]
        if not rows:
            raise RegistryNotFound("scenario not found")
        return rows


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, required=True)
    subs = p.add_subparsers(dest="command", required=True)
    importer = subs.add_parser("import")
    importer.add_argument("report", type=Path)
    listing = subs.add_parser("list")
    listing.add_argument("--kind", choices=("risk", "training"))
    listing.add_argument("--limit", type=int, default=100)
    show = subs.add_parser("show")
    show.add_argument("run_id")
    compare = subs.add_parser("compare")
    compare.add_argument("run_id")
    compare.add_argument("--scenario")
    a = p.parse_args()
    try:
        if a.command == "import":
            result = {"run_id": save_report(a.db, json.loads(a.report.read_text(encoding="utf-8")))}
        elif a.command == "list":
            result = list_runs(a.db, kind=a.kind, limit=a.limit)
        elif a.command == "show":
            result = load_report(a.db, a.run_id)
        else:
            result = policy_metrics(a.db, a.run_id, scenario=a.scenario)
    except (ValueError, OSError, sqlite3.Error) as exc:
        p.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
