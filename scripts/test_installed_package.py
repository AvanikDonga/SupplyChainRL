"""Smoke-check the installed wheel from outside the repository."""
from importlib.metadata import version
from pathlib import Path
import json
import subprocess
import sys
import sysconfig
import tempfile

from rl_supply_chain.inventory import Config
from rl_supply_chain.policy_eval import baseline_policies, compare


def main():
    assert version("rl-supply-chain-optimization") == "0.4.0"
    comparison = json.loads(subprocess.check_output(
        [sys.executable, "-m", "rl_supply_chain.correlated_risk", "--demo"], text=True))
    assert comparison["paired_cost"]["matched_episodes"] == 200
    assert set(comparison["scenarios"]) == {"independent", "coupled"}
    config = Config()
    assert set(compare(config, baseline_policies(config), [1, 2])) == {
        "no_order", "order_up_to"}
    scripts = Path(sysconfig.get_path("scripts"))

    def cli(name, *args, cwd):
        executable = scripts / (name + (".exe" if sys.platform == "win32" else ""))
        return subprocess.check_output([str(executable), *args], cwd=cwd, text=True)

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        # Every entry point must be importable without the optional extras.
        for name in ("sc-fillrate", "sc-orders", "sc-policy", "sc-risk",
                     "sc-registry", "sc-train", "sc-study", "sc-optimize",
                     "sc-portfolio", "sc-portfolio-csv", "sc-network", "sc-inventory-train",
                     "sc-inventory-benchmark", "sc-inventory-study"):
            cli(name, "--help", cwd=root)
        plan = json.loads(cli("sc-inventory-study", "--profile", "preview", "--plan-only", cwd=root))
        assert plan["requested_total_timesteps"] == 4096
        assert len(plan["input"]["skus"]) == 3
        affordable = json.loads(cli("sc-inventory-study", "--profile", "preview",
                                    "--action-variant", "affordable", "--evaluation-set",
                                    "catalog_validation", "--plan-only", cwd=root))
        assert affordable["action_catalog_size"] == 11
        assert affordable["evaluation_set"] == "catalog_validation"
        assert set(affordable["input"]["eval_seeds"]).isdisjoint(plan["input"]["eval_seeds"])

        (root / "demand.csv").write_text(
            "date,warehouse_id,sku_id,demand_units\n2026-01-01,A,X,0\n2026-01-02,A,X,8\n",
            encoding="utf-8")
        demand = json.loads(cli("sc-demand-history", "--input", "demand.csv", cwd=root))
        assert demand["observation_count"] == 2
        assert demand["series"][0]["mean_daily_units"] == 4.0
        assert demand["series"][0]["zero_demand_days"] == 1
        (root / "seasonal.csv").write_text(
            "date,warehouse_id,sku_id,demand_units\n" +
            "".join(f"2026-01-{day:02d},A,X,{day % 2}\n" for day in range(1, 9)),
            encoding="utf-8")
        forecast = json.loads(cli("sc-demand-forecast", "--input", "seasonal.csv",
                                  "--horizon", "2", "--window", "2", "--period", "2", cwd=root))
        assert forecast["evaluated_series_count"] == 1
        assert forecast["series"][0]["models"]["seasonal_naive"]["holdout_metrics"]["mae"] == 0
        procurement = json.loads(cli("sc-procurement", "--demo", cwd=root))
        assert procurement["ordered_units"] == 100
        assert procurement["purchase_cost_cents"] == 800
        assert procurement["unmet_units"] == 0
        schedule = {"config": {"horizon": 1, "initial_stock": 1, "max_order": 2,
                               "holding": 2, "shortage": 3, "unit_order": 4,
                               "fixed_order": 1, "initial_receipts": []},
                    "schedule": [{"order_units": 2, "lead_time": 1, "demand": 2}]}
        (root / "schedule.json").write_text(json.dumps(schedule), encoding="utf-8")
        replay = json.loads(cli("sc-inventory-schedule", "--input", "schedule.json", cwd=root))
        assert replay["summary"]["fill_rate"] == 0.5
        assert replay["summary"]["total_cost_cents"] == 12
        assert replay["terminal_receipts"] == [{"due_day": 2, "units": 2}]
        stochastic = {"config": schedule["config"],
                      "demand": [{"value": 2, "weight": 1}],
                      "lead_time": [{"value": 1, "weight": 1}],
                      "seed": 42, "orders": [2]}
        (root / "stochastic.json").write_text(json.dumps(stochastic), encoding="utf-8")
        sampled = json.loads(cli("sc-inventory-stochastic", "--input", "stochastic.json", cwd=root))
        assert sampled["replay"] == replay
        multi_sku = {"seed": 42, "daily_budget_cents": 9, "episode_budget_cents": 9,
                     "skus": [{"sku_id": "A", "config": schedule["config"],
                               "demand": stochastic["demand"], "lead_time": stochastic["lead_time"]}],
                     "orders": [{"A": 2}]}
        (root / "multi-sku.json").write_text(json.dumps(multi_sku), encoding="utf-8")
        portfolio_replay = json.loads(cli("sc-inventory-multi-sku", "--input", "multi-sku.json", cwd=root))
        assert portfolio_replay["summary"]["purchase_spend_cents"] == 9
        assert portfolio_replay["summary"]["remaining_episode_budget_cents"] == 0
        assert portfolio_replay["days"][0]["items"]["A"] == replay["days"][0]
        comparison_input = {key: multi_sku[key] for key in (
            "skus", "daily_budget_cents", "episode_budget_cents")}
        comparison_input.update(targets={"A": 3}, seeds=[42, 43])
        (root / "comparison.json").write_text(json.dumps(comparison_input), encoding="utf-8")
        baselines = json.loads(cli("sc-inventory-baselines", "--input", "comparison.json", cwd=root))
        assert baselines["policies"]["no_order"]["mean_purchase_spend_cents"] == 0
        assert baselines["policies"]["order_up_to"]["mean_purchase_spend_cents"] == 9
        assert baselines["policies"]["shortage_priority"]["episodes"] == baselines["policies"]["order_up_to"]["episodes"]
        replenishment_config = {
            "warehouse_id": "A", "sku_id": "X", "model": "seasonal_naive",
            "horizon": 2, "window": 2, "period": 2, "alpha": 0.3,
            "on_hand_units": 0, "confirmed_inbound_units": 0, "buffer_units": 2,
            "deadline_days": 2, "shortage_cost_cents": 10,
            "suppliers": [{"supplier_id": "S", "capacity": 5, "unit_cost_cents": 1,
                           "fixed_order_cost_cents": 0, "lead_time_days": 1}],
        }
        (root / "replenishment.json").write_text(json.dumps(replenishment_config), encoding="utf-8")
        replenishment = json.loads(cli("sc-replenishment", "--history", "seasonal.csv",
                                      "--input", "replenishment.json", cwd=root))
        assert replenishment["replenishment"]["net_requirement_units"] == 3
        assert replenishment["procurement"]["ordered_units"] == 3
        optimization = json.loads(cli("sc-optimize", "--target-max", "10",
                                      "--target-step", "5", "--episodes", "3",
                                      "--service-target", "0", cwd=root))
        assert len(optimization["candidates"]) == 3
        assert optimization["held_out"] is not None
        portfolio = json.loads(cli("sc-portfolio", "--demo", cwd=root))
        assert portfolio["status"] == "feasible"
        assert len(portfolio["allocation"]["items"]) == 3
        (root / "portfolio.csv").write_text(
            "sku_id,targets,service_target\nA,10;20;30,0\nB,10;20;30,0\n", encoding="utf-8")
        csv_report = json.loads(cli("sc-portfolio-csv", "--input", "portfolio.csv",
                                    "--capacity", "60", "--episodes", "3", cwd=root))
        assert csv_report["status"] == "feasible"
        assert len(csv_report["allocation"]["items"]) == 2
        transfers = json.loads(cli("sc-transfers", "--demo", cwd=root))
        assert transfers["total_units_transferred"] == 50
        assert transfers["optimized_cost_cents"] == 1950
        network = json.loads(cli("sc-network", "--demo", cwd=root))
        assert network["status"] == "feasible"
        assert network["allocation"]["planning_capacity_used"] == 70
        report = json.loads(cli("sc-risk", "--episodes", "3", "--bootstrap-samples", "5", cwd=root))
        echelon = json.loads(cli("sc-echelon", "--demo", cwd=root))
        assert echelon["selected_tuning"]["depot_target"] == 15
        assert echelon["held_out"]["all_service_targets_met"]
        disruption = json.loads(cli("sc-echelon-disruption", "--demo", cwd=root))
        assert disruption["paired"]["mean_lost_units_delta"] == 23.75
        recovery = json.loads(cli("sc-recovery", "--demo", cwd=root))
        assert recovery["selected_tuning"]["boost_units"] == 5
        assert recovery["held_out"]["paired"]["mean_lost_units_delta"] == -2.525
        (root / "risk.json").write_text(json.dumps(report), encoding="utf-8")
        cli("sc-registry", "--db", "experiments.sqlite3", "import", "risk.json", cwd=root)
        from rl_supply_chain.experiment_registry import list_runs
        assert len(list_runs(root / "experiments.sqlite3")) == 1
        cli("sc-registry", "--db", "experiments.sqlite3", "list", cwd=root)


if __name__ == "__main__":
    main()
