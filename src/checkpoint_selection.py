"""Select a trained checkpoint using validation metrics only."""
from __future__ import annotations

import math

MODES = ("last", "validation_best")
SERVICE_TARGET = 0.95


def validate_mode(mode: str, diagnostic_interval: int) -> None:
    if mode not in MODES:
        raise ValueError("unknown checkpoint mode")
    if mode == "validation_best" and (type(diagnostic_interval) is not int or diagnostic_interval <= 0):
        raise ValueError("validation_best requires a positive diagnostic interval")


def selection_key(point: dict) -> tuple:
    """Prefer feasible low cost, then highest fill if no candidate is feasible.

    Ties prefer the earlier trained checkpoint, not the untrained model.
    Undefined demand has no service target; rank these candidates after
    defined fill-rate candidates using cost.
    """
    cost = point["mean_episode_cost_cents"]
    fill = point["unit_fill_rate"]
    step = point["timesteps"]
    if (type(step) is not int or step <= 0 or not math.isfinite(cost) or cost < 0
            or (fill is not None and (not math.isfinite(fill) or not 0 <= fill <= 1))):
        raise ValueError("invalid checkpoint validation metrics")
    if fill is None:
        return (2, cost, step)
    if fill >= SERVICE_TARGET:
        return (0, cost, step)
    return (1, -fill, cost, step)


class CheckpointSelector:
    def __init__(self):
        self.best: dict | None = None
        self.candidates = 0

    def consider(self, point: dict) -> bool:
        """Return true exactly when the candidate should replace the saved best."""
        key = selection_key(point)
        self.candidates += 1
        if self.best is None or key < selection_key(self.best):
            self.best = dict(point)
            return True
        return False
