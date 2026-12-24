import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from src.echelon_disruption import compare_disruption
from src.echelon_planning import Depot, Retailer, _episode
from src.recovery_optimization import demo, from_json, optimize_recovery


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.depot = Depot(20, 2, 30, 1, 8, 2)
        self.retailers = [Retailer("A", 10, 20, 8, 2, 3, 80, .1),
                          Retailer("B", 8, 16, 6, 1, 3, 90, .1)]

    def optimize(self, **updates):
        options = dict(outage_start=8, outage_duration=6, outage_cap=0,
                       boosts=[5, 10], recovery_periods=[2, 4], episodes=3)
        return optimize_recovery(self.depot, self.retailers, 15, **(options | updates))

    def test_matched_seeds_and_recovery_only_schedule(self):
        calls = []
        def observe(depot, retailers, target, horizon, seed, **kwargs):
            calls.append((seed, kwargs["target_schedule"], kwargs["purchase_caps"]))
            return _episode(depot, retailers, target, horizon, seed, **kwargs)
        with patch("src.recovery_optimization._episode", side_effect=observe):
            report = self.optimize()
        self.assertEqual(report["status"], "feasible")
        for seed, schedule, caps in calls:
            self.assertTrue(all(t == 15 for t in schedule[:13]))
            self.assertEqual(caps[7:13], (0,)*6)
            self.assertEqual(caps[13:], (30,)*17)
            self.assertTrue(all(t == 15 for t in schedule[17:]))
            self.assertIn(seed, [1700000,1700001,1700002,1800000,1800001,1800002])
        tuning = [c for c in calls if c[0] < 1800000]
        testing = [c for c in calls if c[0] >= 1800000]
        self.assertEqual(len(tuning), 5*3)
        self.assertEqual(len({c[0] for c in testing}), 3)
        selected = report["selected_tuning"]
        expected = (15,)*13+(15+selected["boost_units"],)*selected["recovery_periods"]+(
            15,)*(17-selected["recovery_periods"])
        self.assertIn(expected, {c[1] for c in testing})
        self.assertLessEqual(len({c[1] for c in testing}), 2)

    def test_baseline_matches_disruption_core_and_paired_deltas(self):
        r = self.optimize()
        fixed = compare_disruption(self.depot,self.retailers,15,outage_start=8,
                                   outage_duration=6,outage_cap=0,episodes=3,seed=1800000)
        a,b = r["held_out"]["baseline"],r["held_out"]["selected"]
        self.assertEqual(a["mean_cost_cents"],fixed["disrupted"]["mean_cost_cents"])
        self.assertEqual(a["mean_lost_units"],fixed["disrupted"]["mean_lost_units"])
        self.assertEqual(a["after_event_fill_rate"],fixed["disrupted"]["phases"]["after"]["fill_rate"])
        self.assertAlmostEqual(r["held_out"]["paired"]["mean_cost_delta_cents"],
                               b["mean_cost_cents"]-a["mean_cost_cents"])
        self.assertAlmostEqual(r["held_out"]["paired"]["mean_lost_units_delta"],
                               b["mean_lost_units"]-a["mean_lost_units"])
        self.assertEqual([m["demand"] for m in a["retailers"]],[m["demand"] for m in b["retailers"]])

    def test_tie_prefers_baseline_without_duplicate_evaluation(self):
        depot=Depot(100,1,20,0,0,0)
        retailers=[Retailer("A",100,10,1,1,0,0,0)]
        with patch("src.recovery_optimization._episode", wraps=_episode) as run:
            r=optimize_recovery(depot,retailers,10,outage_start=2,outage_duration=1,outage_cap=0,
                                boosts=[1],recovery_periods=[1],horizon=5,episodes=3)
            self.assertEqual(run.call_count,9)
        self.assertEqual(r["selected_tuning"]["boost_units"],0)
        self.assertEqual(r["held_out"]["baseline"],r["held_out"]["selected"])
        self.assertTrue(all(v==0 for v in r["held_out"]["paired"].values()))

    def test_infeasible_no_held_out_and_no_demand(self):
        r=optimize_recovery(self.depot,[Retailer("Z",0,1,0,1,0,0,0)],15,
                            outage_start=8,outage_duration=6,outage_cap=0,
                            boosts=[5],recovery_periods=[2],episodes=2)
        self.assertEqual(r["status"],"infeasible")
        self.assertIsNone(r["selected_tuning"])
        self.assertIsNone(r["held_out"])
        self.assertIsNone(r["candidates"][0]["fill_rate"])
        json.dumps(r,allow_nan=False)

    def test_validation_and_work_limit(self):
        for update in ({"boosts":[]},{"boosts":[True]},{"boosts":[0]},{"boosts":[5,5]},
                       {"recovery_periods":[18]},{"outage_start":30},{"outage_duration":23},
                       {"outage_cap":30},{"outage_cap":-1},{"test_seed":1700001},
                       {"episodes":True},{"boosts":list(range(1,11)),"recovery_periods":list(range(1,11))},
                       {"horizon":365,"episodes":1000,"boosts":list(range(1,10)),"recovery_periods":list(range(1,10))}):
            with self.subTest(update=update),self.assertRaises(ValueError):
                self.optimize(**update)

    def test_demo_reproducible_json_cli(self):
        r=demo()
        self.assertEqual(r,demo())
        self.assertEqual((r["selected_tuning"]["boost_units"],r["selected_tuning"]["recovery_periods"]),(5,2))
        self.assertAlmostEqual(r["held_out"]["paired"]["mean_lost_units_delta"],-2.525)
        data={k:r[k] for k in ("depot","retailers","horizon","episodes","tuning_seed","test_seed")}
        data.update(target=15,outage_start=8,outage_duration=6,outage_cap=0,
                    boosts=[20,15,10,5],recovery_periods=[8,6,4,2])
        data["retailers"]=data["retailers"][::-1]
        self.assertEqual(from_json(data),r)
        self.assertEqual(json.loads(subprocess.check_output(
            [sys.executable,"-m","src.recovery_optimization","--demo"],text=True)),r)
        with self.assertRaises(ValueError):
            from_json({**data,"path":"unsupported"})
