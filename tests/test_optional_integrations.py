import importlib.util
import os
import random
import unittest

from src.inventory import LIMIT, settle
from src.rust_bridge import settle_batch


REQUIRE_INTEGRATIONS = os.getenv("REQUIRE_INTEGRATIONS") == "1"


class IntegrationTests(unittest.TestCase):
    @unittest.skipUnless(REQUIRE_INTEGRATIONS or os.getenv("INVENTORY_KERNEL"),
                         "Rust binary not configured")
    def test_cross_language_parity(self):
        self.assertTrue(os.getenv("INVENTORY_KERNEL"), "CI requires the Rust binary")
        rng = random.Random(23)
        rows = [(0, 0, 0, 0), (LIMIT, 0, LIMIT, 0), (0, LIMIT, 0, LIMIT)]
        rows += [tuple(rng.randrange(1000) for _ in range(4)) for _ in range(200)]
        self.assertEqual(settle_batch(os.environ["INVENTORY_KERNEL"], rows),
                         [settle(*row) for row in rows])

    @unittest.skipUnless(REQUIRE_INTEGRATIONS or importlib.util.find_spec("gymnasium"),
                         "Gymnasium not installed")
    def test_gymnasium_contract(self):
        self.assertIsNotNone(importlib.util.find_spec("gymnasium"),
                             "CI requires Gymnasium")
        from gymnasium.utils.env_checker import check_env
        from src.gym_inventory import InventoryEnv
        check_env(InventoryEnv(), skip_render_check=True)
        check_env(InventoryEnv(training_variant="normalized_observation"), skip_render_check=True)
        baseline = InventoryEnv()
        scaled = InventoryEnv(training_variant="scaled_reward")
        normalized = InventoryEnv(training_variant="normalized_observation")
        try:
            base_obs, _ = baseline.reset(seed=7)
            scaled_obs, _ = scaled.reset(seed=7)
            normalized_obs, _ = normalized.reset(seed=7)
            self.assertTrue(normalized.observation_space.contains(normalized_obs))
            self.assertTrue((normalized.encode(base_obs) == normalized_obs).all())
            self.assertEqual(normalized.action_space, baseline.action_space)
            self.assertTrue((base_obs == scaled_obs).all())
            self.assertEqual(baseline.observation_space, scaled.observation_space)
            self.assertEqual(baseline.action_space, scaled.action_space)
            for action in [1, 0, 3, 7, 0]:
                left, right = baseline.step(action), scaled.step(action)
                norm = normalized.step(action)
                self.assertTrue(normalized.observation_space.contains(norm[0]))
                self.assertTrue((normalized.encode(left[0]) == norm[0]).all())
                self.assertEqual(left[1:], norm[1:])
                self.assertTrue((left[0] == right[0]).all())
                self.assertAlmostEqual(left[1] / 100, right[1])
                self.assertEqual(left[2:], right[2:])
        finally:
            baseline.close()
            scaled.close()
            normalized.close()


if __name__ == "__main__":
    unittest.main()
