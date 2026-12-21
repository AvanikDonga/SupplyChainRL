"""Reproducible point-in-time benchmark using generated or supplied CSV data."""
from __future__ import annotations

import argparse
import csv
import json
import random
from datetime import timedelta
from pathlib import Path

from .order_data import FIELDS, evaluate_at, load_orders, timestamp


def generate_csv(path: Path, seed: int, pairs: int = 20, days: int = 60) -> None:
    if pairs < 1 or days < 2:
        raise ValueError("pairs >= 1 and days >= 2 required")
    rng = random.Random(seed)
    start = timestamp("2025-01-01T00:00:00Z")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for pair in range(pairs):
            p = rng.uniform(0.4, 0.98)
            for day in range(days):
                order_time = start + timedelta(days=day)
                observed = order_time + timedelta(days=rng.randint(1, 7))
                qty = rng.randint(1, 100)
                received = qty if rng.random() < p else rng.randrange(qty)
                writer.writerow(dict(order_id=f"P{pair:03d}-{day:03d}",
                                     supplier_id=f"S{pair//4:03d}", sku_id=f"SKU{pair:03d}",
                                     ordered_at=order_time.isoformat(),
                                     observed_at=observed.isoformat(),
                                     ordered_qty=qty, received_qty=received))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Existing final-outcome CSV")
    parser.add_argument("--generate", type=Path, help="Write synthetic data to this path")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--cutoff", default="2025-02-10T00:00:00Z")
    parser.add_argument("--test-end", default="2025-03-02T00:00:00Z")
    parser.add_argument("--evaluation-as-of", default="2025-03-09T00:00:00Z")
    parser.add_argument("--min-history", type=int, default=5)
    args = parser.parse_args()
    if bool(args.input) == bool(args.generate):
        parser.error("supply exactly one of --input or --generate")
    try:
        if args.generate:
            generate_csv(args.generate, args.seed)
        result = evaluate_at(load_orders(args.input or args.generate),
                             timestamp(args.cutoff), timestamp(args.test_end),
                             timestamp(args.evaluation_as_of), args.min_history)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps({"data_source": "synthetic" if args.generate else "user_supplied",
                      **result}, indent=2))


if __name__ == "__main__":
    main()
