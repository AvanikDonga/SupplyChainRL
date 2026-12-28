import copy
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

from src.inventory import LIMIT
from src.multi_period_inventory import MultiPeriodInventory, config_from_json, simulate_schedule
from src.stochastic_inventory import (
    MAX_SEED, Distribution, StochasticInventory, generate_scenario,
    simulate_stochastic_schedule,
)

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/stochastic-inventory.json"
DEMAND = Distribution(((2, 1), (4, 2), (7, 1)))
LEAD = Distribution(((1, 2), (3, 1)))


class StochasticTests(unittest.TestCase):
    def test_weight_boundaries_and_canonical_order(self):
        rng = Mock()
        dist = Distribution(((7, 1), (2, 1), (4, 2)))
        self.assertEqual(dist, DEMAND)
        rng.randrange.side_effect = [0, 1, 2, 3]
        self.assertEqual([dist.sample(rng) for _ in range(4)], [2, 4, 4, 7])
        self.assertEqual(rng.randrange.call_args_list, [unittest.mock.call(4)] * 4)

    def test_seeded_scenario_and_independent_streams(self):
        scenario = generate_scenario(100, DEMAND, LEAD, seed=42)
        self.assertEqual(scenario, generate_scenario(100, DEMAND, LEAD, seed=42))
        self.assertNotEqual(scenario, generate_scenario(100, DEMAND, LEAD, seed=43))
        self.assertEqual({s.demand for s in scenario}, {2, 4, 7})
        self.assertEqual({s.lead_time for s in scenario}, {1, 3})
        other = generate_scenario(100, Distribution(((0, 1),)), LEAD, seed=42)
        self.assertEqual([s.lead_time for s in scenario], [s.lead_time for s in other])
        other = generate_scenario(100, DEMAND, Distribution(((2, 1),)), seed=42)
        self.assertEqual([s.demand for s in scenario], [s.demand for s in other])

    def test_online_and_offline_exact_parity(self):
        data = json.loads(EXAMPLE.read_text())
        before = copy.deepcopy(data)
        report = simulate_stochastic_schedule(data)
        self.assertEqual(data, before)
        self.assertEqual(report, simulate_stochastic_schedule(data))
        self.assertEqual(report["replay"],
                         simulate_schedule({"config": data["config"], "schedule": report["schedule"]}))
        env = StochasticInventory(config_from_json(data["config"]), DEMAND, LEAD, seed=42)
        initial = env.observation()
        self.assertEqual(set(asdict(initial)), {"next_day", "on_hand", "pending"})
        results = [asdict(env.step(order)) for order in data["orders"]]
        self.assertEqual(results, report["replay"]["days"])
        self.assertTrue(env.done)
        with self.assertRaises(RuntimeError):
            env.step(0)
        self.assertEqual(env.reset(), initial)
        self.assertEqual([asdict(env.step(order)) for order in data["orders"]], results)
        env.reset(43)
        expected = simulate_stochastic_schedule({**data, "seed": 43})
        self.assertEqual([asdict(env.step(order)) for order in data["orders"]],
                         expected["replay"]["days"])

    def test_constant_outcomes_equal_deterministic_engine(self):
        data = json.loads(EXAMPLE.read_text())
        c = config_from_json(data["config"])
        env = StochasticInventory(c, Distribution(((4, 1),)), Distribution(((2, 3),)), seed=0)
        reference = MultiPeriodInventory(c)
        for action in data["orders"]:
            self.assertEqual(env.step(action), reference.step(action, demand=4, lead_time=2))
            self.assertEqual(env.observation(), reference.observation())

    def test_action_independence_and_invalid_step_atomicity(self):
        data = json.loads(EXAMPLE.read_text())
        c = config_from_json(data["config"])
        left = StochasticInventory(c, DEMAND, LEAD, seed=42)
        right = StochasticInventory(c, DEMAND, LEAD, seed=42)
        start = left.observation()
        for invalid in [-1, True, c.max_order + 1]:
            with self.assertRaises(ValueError):
                left.step(invalid)
            self.assertEqual(left.observation(), start)
        for action in data["orders"]:
            a, b = left.step(action), right.step(1)
            self.assertEqual(a.demand, b.demand)
            if action:
                self.assertEqual(a.order_due_day, b.order_due_day)
        # Failed reset must not change the episode or consume an outcome.
        with self.assertRaises(ValueError):
            left.reset(-1)
        self.assertTrue(left.done)

    def test_distribution_and_seed_validation(self):
        for invalid in [(), [], ((1, 0),), ((True, 1),), ((1, True),),
                        ((1, 1), (1, 2)), ((LIMIT + 1, 1),), ((1, LIMIT + 1),),
                        ((1,),), ([1, 1],)]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Distribution(invalid)
        for invalid in [-1, True, MAX_SEED + 1, 1.5, None]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                generate_scenario(5, DEMAND, LEAD, seed=invalid)
        for invalid in [0, 366]:
            with self.assertRaises(ValueError):
                generate_scenario(5, DEMAND, Distribution(((invalid, 1),)), seed=0)
        for invalid in [0, 367, True]:
            with self.assertRaises(ValueError):
                generate_scenario(invalid, DEMAND, LEAD, seed=0)

    def test_replay_strict_input(self):
        for change in [
            lambda x: x.update(extra=0),
            lambda x: x.update(orders=[]),
            lambda x: x["orders"].__setitem__(0, True),
            lambda x: x["demand"][0].update(extra=0),
            lambda x: x.update(lead_time=[]),
            lambda x: x.update(seed=None),
            lambda x: x["config"].pop("holding"),
        ]:
            data = json.loads(EXAMPLE.read_text())
            change(data)
            with self.assertRaises(ValueError):
                simulate_stochastic_schedule(data)

    def test_cli(self):
        cmd = [sys.executable, "-m", "src.stochastic_inventory", "--input"]
        output = subprocess.check_output([*cmd, str(EXAMPLE)], text=True)
        self.assertEqual(json.loads(output), simulate_stochastic_schedule(json.loads(EXAMPLE.read_text())))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            for raw in ['{"seed": 1, "seed": 2}', " " * 1_000_001, "{"]:
                path.write_text(raw)
                result = subprocess.run([*cmd, str(path)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)
                self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
