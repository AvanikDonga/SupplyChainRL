"""Validate daily demand histories without imputing missing observations."""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import date, timedelta
import io
import json
from pathlib import Path
import re

MAX_CSV_BYTES = 1_000_000
MAX_ROWS = 10_000
MAX_SERIES = 256
MAX_DAILY_UNITS = 1_000_000
FIELDS = {"date", "warehouse_id", "sku_id", "demand_units"}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_UNITS = re.compile(r"[0-9]{1,7}")


@dataclass(frozen=True)
class DemandSeries:
    """Ordered, contiguous daily demand observations for a warehouse/SKU pair."""

    warehouse_id: str
    sku_id: str
    start_date: date
    daily_units: tuple[int, ...]


def parse_history(text: str) -> tuple[DemandSeries, ...]:
    """Parse bounded CSV data, rejecting missing days and duplicates per series."""
    if len(text.encode("utf-8")) > MAX_CSV_BYTES:
        raise ValueError("CSV input exceeds 1 MB")
    reader = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    groups: dict[tuple[str, str], dict[date, int]] = {}
    count = 0
    try:
        header = [cell.strip() for cell in next(reader, [])]
        if len(header) != len(FIELDS) or set(header) != FIELDS:
            raise ValueError("CSV requires exactly date, warehouse_id, sku_id, demand_units")
        for row in reader:
            if not row:
                continue
            count += 1
            if count > MAX_ROWS:
                raise ValueError("CSV exceeds the observation limit")
            if len(row) != len(header):
                raise ValueError(f"row {reader.line_num}: column count does not match header")
            values = dict(zip(header, (cell.strip() for cell in row)))
            warehouse, sku = values["warehouse_id"], values["sku_id"]
            if not _ID.fullmatch(warehouse) or not _ID.fullmatch(sku):
                raise ValueError(f"row {reader.line_num}: invalid warehouse or SKU identifier")
            raw_date = values["date"]
            if not _DATE.fullmatch(raw_date):
                raise ValueError(f"row {reader.line_num}: date must be YYYY-MM-DD")
            try:
                day = date.fromisoformat(raw_date)
            except ValueError:
                raise ValueError(f"row {reader.line_num}: invalid calendar date") from None
            raw_units = values["demand_units"]
            if not _UNITS.fullmatch(raw_units) or int(raw_units) > MAX_DAILY_UNITS:
                raise ValueError(f"row {reader.line_num}: demand must be an integer in [0, 1000000]")
            key = (warehouse, sku)
            if key not in groups:
                if len(groups) >= MAX_SERIES:
                    raise ValueError("CSV exceeds the warehouse/SKU series limit")
                groups[key] = {}
            observations = groups[key]
            if day in observations:
                raise ValueError(f"row {reader.line_num}: duplicate daily observation")
            observations[day] = int(raw_units)
    except csv.Error:
        raise ValueError("malformed CSV input") from None
    if not groups:
        raise ValueError("CSV must contain at least one observation")

    result = []
    for (warehouse, sku), observations in sorted(groups.items()):
        days = sorted(observations)
        if (days[-1] - days[0]).days + 1 != len(days):
            raise ValueError("missing daily observations within a warehouse/SKU series")
        result.append(DemandSeries(warehouse, sku, days[0],
                                   tuple(observations[day] for day in days)))
    return tuple(result)


def summarize_history(text: str) -> dict:
    """Produce deterministic descriptive statistics using only supplied observations."""
    series = parse_history(text)
    items = []
    for item in series:
        units = item.daily_units
        items.append({
            "warehouse_id": item.warehouse_id,
            "sku_id": item.sku_id,
            "first_date": item.start_date.isoformat(),
            "last_date": (item.start_date + timedelta(days=len(units) - 1)).isoformat(),
            "observations": len(units),
            "total_demand_units": sum(units),
            "mean_daily_units": sum(units) / len(units),
            "zero_demand_days": units.count(0),
            "peak_daily_units": max(units),
        })
    return {
        "schema_version": 1,
        "kind": "daily_demand_history_summary",
        "series_count": len(items),
        "observation_count": sum(item["observations"] for item in items),
        "series": items,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="UTF-8 daily demand CSV")
    args = parser.parse_args()
    try:
        with args.input.open("rb") as file:
            data = file.read(MAX_CSV_BYTES + 1)
        if len(data) > MAX_CSV_BYTES:
            raise ValueError("CSV input exceeds 1 MB")
        report = summarize_history(data.decode("utf-8-sig"))
    except (OSError, UnicodeError):
        parser.error("unable to read UTF-8 CSV input")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
