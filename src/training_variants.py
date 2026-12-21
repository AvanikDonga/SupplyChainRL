"""Controlled training variants; evaluation always uses original simulator cents."""
from __future__ import annotations

from .inventory import Config

REWARD_DIVISORS = {"baseline": 1, "scaled_reward": 100, "normalized_observation": 1}


def reward_divisor(variant: str) -> int:
    if not isinstance(variant, str) or variant not in REWARD_DIVISORS:
        raise ValueError("unknown training variant")
    return REWARD_DIVISORS[variant]


def observation_encoding(variant: str) -> str:
    reward_divisor(variant)
    return "bounds_v1" if variant == "normalized_observation" else "raw_v1"


def observation_bounds(config: Config) -> tuple[int, ...]:
    return (config.horizon, config.initial_stock + config.horizon * config.max_order,
            config.max_demand, *([config.max_order] * config.lead_time))


def observation_encoder(config: Config, variant: str):
    """Freeze scales from the training config, never from evaluation scenarios."""
    bounds = observation_bounds(config)
    scales = tuple(max(1, bound) for bound in bounds)
    normalized = observation_encoding(variant) == "bounds_v1"

    def encode(obs):
        if len(obs) != len(bounds):
            raise ValueError("observation dimension does not match training configuration")
        # No clipping: stress demand larger than the training bound remains visible.
        return tuple(value / scale for value, scale in zip(obs, scales)) if normalized else tuple(obs)

    return encode
