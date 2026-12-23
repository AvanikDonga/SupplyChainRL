"""Convert bounded spreadsheet-style SKU scenarios into reproducible portfolio reports."""
from __future__ import annotations

import argparse
import csv
from dataclasses import fields
import io
import json
from pathlib import Path
import re

from .inventory import Config
from .portfolio_optimization import MAX_CANDIDATES, MAX_SKUS, from_json

MAX_CSV_BYTES = 1_000_000
REQUIRED = {"sku_id", "targets"}
CONFIG_FIELDS = {field.name for field in fields(Config)}
OPTIONAL = {"service_target", "space_per_unit"} | CONFIG_FIELDS
FLOAT_FIELDS = {"service_target", "supplier_fill_prob"}
SUMMARY_FIELDS = (
    "schema_version", "status", "sku_id", "planning_capacity", "capacity_used",
    "capacity_remaining", "episodes_per_evaluation", "service_target", "space_per_unit",
    "tuning_seed_start", "test_seed_start", "selected_target_units", "sku_capacity_used",
    "tuning_aggregate_fill_rate", "held_out_aggregate_fill_rate",
    "tuning_mean_cost_cents", "held_out_mean_cost_cents", "held_out_total_lost_units",
    "held_out_service_target_met",
)


def _integer(value: str) -> int:
    if not re.fullmatch(r"[0-9]{1,7}", value):
        raise ValueError("integer fields must contain 1–7 ASCII digits")
    return int(value)


def _fraction(value: str) -> float:
    if len(value) > 32 or not re.fullmatch(r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)", value):
        raise ValueError("fraction fields must be decimal numbers in [0, 1]")
    result = float(value)
    if not 0 <= result <= 1:
        raise ValueError("fraction fields must be decimal numbers in [0, 1]")
    return result


def parse_csv(text: str) -> list[dict]:
    """Read one SKU per row, semicolon-separated targets, and optional simulator fields."""
    if len(text.encode("utf-8")) > MAX_CSV_BYTES:
        raise ValueError("CSV input exceeds 1 MB")
    reader = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        header = [cell.strip() for cell in next(reader, [])]
        if (not REQUIRED <= set(header) or set(header) - (REQUIRED | OPTIONAL)
                or len(set(header)) != len(header)):
            raise ValueError("CSV requires unique sku_id and targets columns and only known optional fields")
        skus = []
        candidates = 0
        for row in reader:
            if not row:
                continue
            if len(skus) >= MAX_SKUS:
                raise ValueError("CSV exceeds the SKU limit")
            if len(row) != len(header):
                raise ValueError("CSV row length does not match header")
            values = dict(zip(header, (cell.strip() for cell in row)))
            targets = [_integer(cell.strip()) for cell in values.pop("targets").split(";")]
            candidates += len(targets)
            if candidates > MAX_CANDIDATES:
                raise ValueError("CSV exceeds the total candidate limit")
            item: dict = {"sku_id": values.pop("sku_id"), "targets": targets, "config": {}}
            for field, value in values.items():
                if not value:
                    continue
                number = _fraction(value) if field in FLOAT_FIELDS else _integer(value)
                if field in CONFIG_FIELDS:
                    item["config"][field] = number
                else:
                    item[field] = number
            skus.append(item)
    except csv.Error as exc:
        raise ValueError("malformed CSV input") from exc
    if not skus:
        raise ValueError("CSV must contain at least one SKU")
    return skus


def optimize_csv(text: str, *, capacity: int, episodes: int = 100,
                 tuning_seed: int = 500_000, test_seed: int = 600_000) -> dict:
    """Use the same validation, seed handling, optimizer and report schema as JSON input."""
    return from_json({"skus": parse_csv(text), "capacity": capacity, "episodes": episodes,
                      "tuning_seed": tuning_seed, "test_seed": test_seed})


def summary_csv(report: dict) -> str:
    """Export a SKU-level allocation summary of a trusted optimizer report, not raw input."""
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=SUMMARY_FIELDS, lineterminator="\r\n")
    writer.writeheader()
    allocation = report["allocation"]
    items = {item["sku_id"]: item for item in allocation["items"]} if allocation else {}
    for sku in report["skus"]:
        sku_id = sku["sku_id"]
        # IDs may begin with a hyphen; prevent spreadsheet formula interpretation.
        spreadsheet_id = "'" + sku_id if sku_id.startswith("-") else sku_id
        values = {
            "schema_version": report["schema_version"], "status": report["status"],
            "sku_id": spreadsheet_id, "planning_capacity": report["planning_capacity"],
            "capacity_used": allocation["planning_capacity_used"] if allocation else None,
            "capacity_remaining": allocation["planning_capacity_remaining"] if allocation else None,
            "episodes_per_evaluation": report["episodes_per_evaluation"],
            "service_target": sku["service_target"], "space_per_unit": sku["space_per_unit"],
            "tuning_seed_start": sku["tuning_seed_start"], "test_seed_start": sku["test_seed_start"],
        }
        if allocation:
            item = items[sku_id]
            tuning, held = item["selected_tuning"], item["held_out"]
            values.update(
                selected_target_units=tuning["target_units"], sku_capacity_used=tuning["planning_capacity"],
                tuning_aggregate_fill_rate=tuning["metrics"]["aggregate_fill_rate"],
                held_out_aggregate_fill_rate=held["metrics"]["aggregate_fill_rate"],
                tuning_mean_cost_cents=tuning["metrics"]["mean_cost_cents"],
                held_out_mean_cost_cents=held["metrics"]["mean_cost_cents"],
                held_out_total_lost_units=held["metrics"]["total_lost_units"],
                held_out_service_target_met=held["meets_service_target"],
            )
        writer.writerow(values)
    return output.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="CSV scenario specification")
    parser.add_argument("--capacity", required=True, type=int)
    parser.add_argument("--episodes", type=int, default=100)
    parser.add_argument("--tuning-seed", type=int, default=500_000)
    parser.add_argument("--test-seed", type=int, default=600_000)
    parser.add_argument("--format", choices=("json", "csv"), default="json",
                        help="full JSON report or compact allocation CSV")
    args = parser.parse_args()
    try:
        with args.input.open("rb") as file:
            data = file.read(MAX_CSV_BYTES + 1)
        if len(data) > MAX_CSV_BYTES:
            raise ValueError("CSV input exceeds 1 MB")
        report = optimize_csv(data.decode("utf-8-sig"), capacity=args.capacity, episodes=args.episodes,
                              tuning_seed=args.tuning_seed, test_seed=args.test_seed)
    except (OSError, UnicodeError):
        parser.error("unable to read UTF-8 CSV input")
    except ValueError as exc:
        parser.error(str(exc))
    if args.format == "csv":
        # Avoid text newline translation on Windows (CSV already contains CRLF).
        import sys
        sys.stdout.buffer.write(summary_csv(report).encode("utf-8"))
    else:
        print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
