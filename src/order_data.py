"""Strict order-outcome ingestion and point-in-time forecasting features."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Iterable, TextIO

FIELDS = ("order_id", "supplier_id", "sku_id", "ordered_at", "observed_at",
          "ordered_qty", "received_qty")


def timestamp(value: str) -> datetime:
    """Parse ISO-8601 time with an explicit timezone and normalize to UTC."""
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")
    return dt.astimezone(timezone.utc)


def quantity(value: str, *, positive: bool = False) -> Decimal:
    try:
        result = Decimal(value)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("invalid quantity") from exc
    if not result.is_finite() or result < 0 or (positive and result == 0):
        raise ValueError("quantity must be finite and nonnegative; ordered_qty must be positive")
    return result


@dataclass(frozen=True)
class OrderOutcome:
    order_id: str
    supplier_id: str
    sku_id: str
    ordered_at: datetime
    observed_at: datetime
    ordered_qty: Decimal
    received_qty: Decimal

    @property
    def pair(self) -> tuple[str, str]:
        return self.supplier_id, self.sku_id

    @property
    def filled(self) -> int:
        return int(self.received_qty >= self.ordered_qty)


def read_orders(stream: TextIO) -> list[OrderOutcome]:
    """Read a final-outcome CSV. Reject malformed rows and duplicate order IDs."""
    reader = csv.DictReader(stream)
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("missing or duplicate CSV headers")
    if set(reader.fieldnames) != set(FIELDS):
        raise ValueError("unexpected CSV schema; expected " + ", ".join(FIELDS))
    orders = []
    seen = set()
    for line, row in enumerate(reader, start=2):
        try:
            if None in row or any(row.get(key) is None for key in FIELDS):
                raise ValueError("unexpected number of CSV fields")
            ids = tuple(row[key].strip() for key in FIELDS[:3])
            if not all(ids):
                raise ValueError("identifiers cannot be empty")
            if ids[0] in seen:
                raise ValueError("duplicate order_id")
            ordered, observed = timestamp(row["ordered_at"]), timestamp(row["observed_at"])
            if observed < ordered:
                raise ValueError("observed_at precedes ordered_at")
            order = OrderOutcome(*ids, ordered, observed,
                                 quantity(row["ordered_qty"], positive=True),
                                 quantity(row["received_qty"]))
        except (ValueError, TypeError, AttributeError, OverflowError) as exc:
            raise ValueError(f"CSV row {line}: {exc}") from exc
        seen.add(order.order_id)
        orders.append(order)
    return sorted(orders, key=lambda order: (order.ordered_at, order.order_id))


def load_orders(path: str | Path) -> list[OrderOutcome]:
    with open(path, encoding="utf-8", newline="") as stream:
        return read_orders(stream)


@dataclass(frozen=True)
class PairFeatures:
    observed_orders: int
    historical_fill_rate: float | None


def features_at(orders: Iterable[OrderOutcome], cutoff: datetime) -> dict[tuple[str, str], PairFeatures]:
    """Use only final outcomes available strictly before the forecast cutoff."""
    if cutoff.utcoffset() is None:
        raise ValueError("cutoff must include a timezone")
    totals: dict[tuple[str, str], list[int]] = {}
    for order in orders:
        if order.ordered_at < cutoff and order.observed_at < cutoff:
            counts = totals.setdefault(order.pair, [0, 0])
            counts[0] += 1
            counts[1] += order.filled
    return {pair: PairFeatures(n, filled / n)
            for pair, (n, filled) in totals.items()}


def evaluate_at(orders: Iterable[OrderOutcome], cutoff: datetime,
                test_end: datetime, evaluation_as_of: datetime,
                min_history: int = 5) -> dict:
    """Frozen-cutoff benchmark with a later, explicit outcome maturity date.

    A test order is scored only once its outcome is known by evaluation_as_of.
    Report pending and cold-start exclusions so metric coverage is explicit.
    """
    if any(dt.utcoffset() is None for dt in (cutoff, test_end, evaluation_as_of)):
        raise ValueError("all timestamps must be timezone-aware")
    if not cutoff < test_end <= evaluation_as_of or min_history < 1:
        raise ValueError("require cutoff < test_end <= evaluation_as_of and min_history >= 1")
    orders = list(orders)
    features = features_at(orders, cutoff)
    scores: dict[tuple[str, str], list[tuple[float, int]]] = {}
    pending = cold = total = 0
    for order in orders:
        if not cutoff <= order.ordered_at < test_end:
            continue
        total += 1
        if order.observed_at > evaluation_as_of:
            pending += 1
            continue
        context = features.get(order.pair)
        if context is None or context.observed_orders < min_history:
            cold += 1
            continue
        prediction = context.historical_fill_rate
        assert prediction is not None
        scores.setdefault(order.pair, []).append((prediction, order.filled))
    n = sum(map(len, scores.values()))
    pair_errors = []
    pair_briers = []
    for records in scores.values():
        predictions, outcomes = zip(*records)
        pair_errors.append(abs(sum(predictions)/len(records) - sum(outcomes)/len(records)))
        pair_briers.append(sum((p-y)**2 for p,y in records)/len(records))
    return {
        "cutoff": cutoff.isoformat(), "test_end": test_end.isoformat(),
        "evaluation_as_of": evaluation_as_of.isoformat(),
        "min_history": min_history,
        "test_orders": total, "scored_orders": n, "pending_outcomes": pending,
        "cold_start_orders": cold, "scored_pairs": len(scores),
        "coverage": n/total if total else None,
        "macro_fill_rate_mae": sum(pair_errors)/len(pair_errors) if pair_errors else None,
        "macro_brier_score": sum(pair_briers)/len(pair_briers) if pair_briers else None,
    }
