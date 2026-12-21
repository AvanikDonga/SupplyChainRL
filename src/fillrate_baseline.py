"""Leakage-resistant historical-mean benchmark on synthetic order sequences."""
from __future__ import annotations

import argparse
import json
import random
from statistics import mean
from typing import Sequence


def evaluate_pair(sequence: Sequence[int], horizon: int) -> dict[str, float]:
    """Fit on the prefix only; score the untouched suffix."""
    if type(horizon) is not int or not 0 < horizon < len(sequence):
        raise ValueError("horizon must be a positive integer shorter than sequence")
    if any(v not in (0, 1) for v in sequence):
        raise ValueError("sequence must contain binary fill outcomes")
    history, future = sequence[:-horizon], sequence[-horizon:]
    prediction = mean(history)
    actual = mean(future)
    return {
        "predicted_fill_rate": prediction,
        "observed_fill_rate": actual,
        "absolute_error": abs(prediction - actual),
        "brier_score": mean((prediction - outcome) ** 2 for outcome in future),
    }


def synthetic_sequences(seed: int, pairs: int, orders: int) -> list[list[int]]:
    """Generate independent Bernoulli sequences with heterogeneous pair rates."""
    if pairs < 1 or orders < 2:
        raise ValueError("pairs >= 1 and orders >= 2 are required")
    rng = random.Random(seed)
    sequences = []
    for _ in range(pairs):
        probability = rng.uniform(0.35, 0.98)
        sequences.append([int(rng.random() < probability) for _ in range(orders)])
    return sequences


def benchmark(seed: int = 42, pairs: int = 100, orders: int = 80,
              horizon: int = 10) -> dict:
    """Aggregate equally weighted pair metrics; no model tuning on the suffix."""
    scores = [evaluate_pair(seq, horizon)
              for seq in synthetic_sequences(seed, pairs, orders)]
    return {
        "dataset": "synthetic_independent_bernoulli",
        "model": "historical_mean",
        "seed": seed,
        "pairs": pairs,
        "orders_per_pair": orders,
        "test_horizon": horizon,
        "macro_fill_rate_mae": mean(s["absolute_error"] for s in scores),
        "macro_brier_score": mean(s["brier_score"] for s in scores),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--pairs", type=int, default=100)
    parser.add_argument("--orders", type=int, default=80)
    parser.add_argument("--horizon", type=int, default=10)
    args = parser.parse_args()
    try:
        result = benchmark(args.seed, args.pairs, args.orders, args.horizon)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
