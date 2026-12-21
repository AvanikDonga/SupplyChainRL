"""Optional Gymnasium adapter for DQN/PPO discrete-action learning."""
from __future__ import annotations

import gymnasium as gym
import numpy as np

from .inventory import Config, Inventory
from .training_variants import observation_bounds, observation_encoder, reward_divisor


class InventoryEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, config: Config = Config(), *, training_variant: str = "baseline"):
        super().__init__()
        self.config = config
        self.reward_divisor = reward_divisor(training_variant)
        self.core = Inventory(config)
        self.action_space = gym.spaces.Discrete(config.max_order + 1)
        self._encode = observation_encoder(config, training_variant)
        highest = self.encode(observation_bounds(config))
        self.observation_space = gym.spaces.Box(
            low=np.zeros(len(highest), dtype=np.float32),
            high=np.asarray(highest, dtype=np.float32), dtype=np.float32)

    def encode(self, obs):
        return np.asarray(self._encode(obs), dtype=np.float32)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        core_seed = int(self.np_random.integers(0, 2**63 - 1))
        obs = self.core.reset(core_seed)
        return self.encode(obs), {}

    def step(self, action):
        if not self.action_space.contains(action):
            raise ValueError("action outside discrete action space")
        obs, reward, terminated, info = self.core.step(int(action))
        return self.encode(obs), float(reward) / self.reward_divisor, terminated, False, info
