import json
import subprocess
import sys
import unittest

from src.echelon_disruption import compare_disruption, demo, from_json
from src.echelon_planning import Depot, Retailer, _episode


class DisruptionTests(unittest.TestCase):
    def setUp(self):
        self.depot = Depot(20, 2, 30, 1, 8, 2)
        self.retailers = [Retailer("A", 10, 20, 8, 2, 3, 80, .8),
                          Retailer("B", 8, 16, 6, 1, 3, 90, .8)]

    def compare(self, **updates):
        options = dict(outage_start=8, outage_duration=6, outage_cap=0, episodes=5)
        return compare_disruption(self.depot, self.retailers, 15, **(options | updates))

    def test_no_op_capacity_matches_all_metrics(self):
        result = self.compare(outage_cap=30)
        self.assertEqual(result["normal"], result["disrupted"])
        self.assertTrue(all(v == 0 for v in result["paired"].values()))

    def test_same_demand_and_before_phase(self):
        result = self.compare()
        a, b = result["normal"], result["disrupted"]
        self.assertEqual(a["phases"]["before"], b["phases"]["before"])
        self.assertEqual(a["periods"][:7], b["periods"][:7])
        self.assertEqual([p["demand"] for p in a["periods"]],
                         [p["demand"] for p in b["periods"]])
        self.assertTrue(all(p["mean_purchased"] == 0 for p in b["periods"][7:13]))
        self.assertAlmostEqual(result["paired"]["mean_cost_delta_cents"],
                               b["mean_cost_cents"]-a["mean_cost_cents"])
        self.assertAlmostEqual(result["paired"]["mean_lost_units_delta"],
                               b["mean_lost_units"]-a["mean_lost_units"])
        for scenario in (a, b):
            self.assertEqual(sum(p["demand"]-p["served"] for p in scenario["periods"])/5,
                             scenario["mean_lost_units"])

    def test_existing_orders_arrive_and_capacity_recovers(self):
        depot = Depot(0, 2, 10, 0, 1, 1)
        retailers = [Retailer("A", 0, 10, 0, 1, 0, 0)]
        trace = []
        row = _episode(depot, retailers, 10, 6, 1,
                       purchase_caps=(10, 0, 0, 10, 10, 10), trace=trace)
        self.assertEqual([p["received"] for p in trace], [0, 0, 10, 0, 0, 10])
        self.assertEqual([p["purchased"] for p in trace], [10, 0, 0, 10, 0, 0])
        self.assertEqual(row["purchased_units"], row["depot_stock"] +
                         row["upstream_in_transit"] + row["dispatched_units"])
        self.assertEqual(row["dispatched_units"], sum(row["retailer_stock"]) +
                         sum(row["retailer_in_transit"]) + sum(row["served"]))

    def test_partial_cap_and_boundary_phases(self):
        r = self.compare(outage_start=1, outage_duration=30, outage_cap=2)
        self.assertIsNone(r["normal"]["phases"]["before"])
        self.assertIsNone(r["disrupted"]["phases"]["after"])
        self.assertTrue(all(p["mean_purchased"] <= 2 for p in r["disrupted"]["periods"]))

    def test_zero_demand_is_undefined(self):
        result = compare_disruption(self.depot, [Retailer("Z", 0, 2, 0, 1, 0, 0, 0)],
                                    5, outage_start=1, outage_duration=1, outage_cap=0, episodes=2)
        for scenario in ("normal", "disrupted"):
            self.assertIsNone(result[scenario]["fill_rate"])
            self.assertIsNone(result[scenario]["retailers"][0]["fill_rate"])
            self.assertFalse(result[scenario]["retailers"][0]["meets_service_target"])
        json.dumps(result, allow_nan=False)

    def test_limits_and_types(self):
        for update in ({"outage_start": 0}, {"outage_start": 29, "outage_duration": 3},
                       {"outage_duration": 0}, {"outage_duration": True},
                       {"outage_cap": -1}, {"outage_cap": 31}, {"outage_cap": 2.0},
                       {"seed": True}, {"episodes": 1001}, {"horizon": 366}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.compare(**update)
        with self.assertRaises(ValueError):
            compare_disruption(Depot(0, 30, 1, 0, 0, 0),
                               [Retailer(str(i), 0, 1, 1, 30, 0, 0) for i in range(10)],
                               1, outage_start=1, outage_duration=1, outage_cap=0,
                               horizon=365, episodes=1000)

    def test_demo_round_trip_cli_and_order_independence(self):
        r = demo()
        self.assertEqual(r, demo())
        self.assertAlmostEqual(r["paired"]["mean_lost_units_delta"], 23.75)
        self.assertAlmostEqual(r["paired"]["mean_cost_delta_cents"], 1079.85)
        data = {k: r[k] for k in ("depot", "retailers", "horizon", "episodes", "seed")}
        data.update(target=r["depot_target"], outage_start=r["outage"]["start"],
                    outage_duration=r["outage"]["duration"], outage_cap=r["outage"]["purchase_cap"])
        data["retailers"] = data["retailers"][::-1]
        self.assertEqual(from_json(data), r)
        self.assertEqual(json.loads(subprocess.check_output(
            [sys.executable, "-m", "src.echelon_disruption", "--demo"], text=True)), r)
        with self.assertRaises(ValueError):
            from_json({**data, "path": "unsupported"})
