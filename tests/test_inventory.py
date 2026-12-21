import random
import unittest

from src.inventory import Config, Inventory, LIMIT, Settlement, settle


class InventoryTests(unittest.TestCase):
    def test_settlement(self):
        self.assertEqual(settle(3, 7, 5, 80), Settlement(3, 4, 0, 320))
        self.assertEqual(settle(10, 3, 5, 80), Settlement(3, 0, 7, 35))
        self.assertEqual(settle(LIMIT, 0, LIMIT, 0).cost, LIMIT * LIMIT)

    def test_ledger(self):
        rng = random.Random(5)
        for _ in range(100):
            stock, demand = rng.randrange(100), rng.randrange(100)
            r = settle(stock, demand, 5, 80)
            self.assertEqual(r.served + r.stock, stock)
            self.assertEqual(r.served + r.lost, demand)

    def test_delay_and_partial_receipt(self):
        model = Inventory(Config(horizon=4, initial_stock=0, max_demand=0,
                                 lead_time=2, supplier_fill_prob=0), 42)
        for action, expected in [(8, 0), (0, 0), (0, 4)]:
            _, _, _, info = model.step(action)
            self.assertEqual(info["received"], expected)
        self.assertEqual(model.stock, 4)

    def test_seed_matched_demand_across_actions(self):
        a, b = Inventory(seed=3), Inventory(seed=3)
        for _ in range(a.config.horizon):
            self.assertEqual(a.step(0)[3]["demand"], b.step(5)[3]["demand"])

    def test_reward_cost_and_terminal(self):
        model = Inventory(Config(horizon=2, lead_time=1), 1)
        for i in range(2):
            _, reward, done, info = model.step(2)
            self.assertEqual(reward, -info["total_cost"])
            self.assertEqual(done, i == 1)
        with self.assertRaises(RuntimeError):
            model.step(0)
        self.assertEqual(model.reset(1)[0], 0)

    def test_validation(self):
        for action in (-1, 11, 1.5, True):
            with self.assertRaises(ValueError):
                Inventory().step(action)
        with self.assertRaises(ValueError):
            Config(supplier_fill_prob=1.1)
        with self.assertRaises(ValueError):
            settle(-1, 0, 0, 0)


if __name__ == "__main__":
    unittest.main()
