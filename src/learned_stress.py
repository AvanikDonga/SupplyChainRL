"""Evaluate trusted, locally trained checkpoints under synthetic inventory stress."""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
from typing import Callable

from .inventory import Config, LIMIT
from .training_variants import observation_encoding, reward_divisor
from .checkpoint_selection import MODES
from .policy_eval import compare, no_order, order_up_to, Policy
from .risk_analysis import paired_cost_delta, summarize_risk


def stress_scenarios(config: Config) -> dict[str, Config]:
    """Shift supply, demand and initial stock without changing model input dimensions."""
    demand = min(LIMIT, max(1, (config.max_demand * 3 + 1) // 2))
    fill = config.supplier_fill_prob / 2
    return {
        "nominal": config,
        "supplier_disruption": replace(config, supplier_fill_prob=fill),
        "demand_surge": replace(config, max_demand=demand),
        "initial_stock_shortage": replace(config, initial_stock=config.initial_stock // 2),
        "combined_stress": replace(config, supplier_fill_prob=fill, max_demand=demand),
    }


def evaluate_stress(config: Config, learned: dict[str, Policy], *, episodes: int = 200,
                    seed: int = 200_000, service_target: float = 0.95,
                    bootstrap_samples: int = 1000) -> dict:
    if (not learned or not set(learned) <= {"dqn", "ppo"}
            or type(episodes) is not int or episodes < 2
            or type(seed) is not int or seed < 0 or seed + episodes > 2**32
            or not 0 <= service_target <= 1
            or type(bootstrap_samples) is not int or bootstrap_samples < 1):
        raise ValueError("invalid algorithms, episode count, seed range, service target or bootstrap count")
    target = (config.max_demand * (config.lead_time + 2) + 1) // 2
    buffered_target = target + config.max_demand
    scenarios = {}
    for name, scenario in stress_scenarios(config).items():
        policies = {"no_order": no_order, "nominal_target": order_up_to(scenario, target),
                    "buffered_target": order_up_to(scenario, buffered_target), **learned}
        rows = {key: value["episodes"] for key, value in
                compare(scenario, policies, range(seed, seed + episodes)).items()}

        def delta(candidate: str) -> dict:
            return paired_cost_delta(rows["nominal_target"], rows[candidate],
                                     bootstrap_samples=bootstrap_samples, seed=seed + episodes)

        scenarios[name] = {
            "config": asdict(scenario),
            "policies": {key: summarize_risk(value, service_target) for key, value in rows.items()},
            "buffered_vs_nominal": delta("buffered_target"),
            "learned_vs_nominal": {key: delta(key) for key in learned},
            "episodes": rows,
        }
    return {
        "scope": ("Synthetic robustness evaluation of fixed checkpoints, not calibrated "
                  "supplier risk or evidence of learning convergence."),
        "report_type": "learned_stress_v1",
        "backend": "sb3",
        "episodes_per_scenario_policy": episodes, "seed_start": seed,
        "service_target": service_target, "bootstrap_samples": bootstrap_samples,
        "policy_targets_units": {"nominal_target": target, "buffered_target": buffered_target},
        "scenarios": scenarios,
    }


def _load_metadata(directory: Path, algorithm: str, seed: int, episodes: int) -> tuple[Config, dict]:
    try:
        report = json.loads((directory / "results.json").read_text(encoding="utf-8"))
        if report["algorithm"] != algorithm:
            raise ValueError("checkpoint report algorithm mismatch")
        train_seed = report["train_seed"]
        eval_seeds = report["eval_seeds"]
        if (type(train_seed) is not int or not 0 <= train_seed < 2**32
                or not isinstance(eval_seeds, list) or not eval_seeds
                or any(type(s) is not int or not 0 <= s < 2**32 for s in eval_seeds)
                or len(set(eval_seeds)) != len(eval_seeds)):
            raise ValueError("invalid checkpoint seed metadata")
        if any(seed <= s < seed + episodes for s in [train_seed, *eval_seeds]):
            raise ValueError("stress seeds overlap reported training or evaluation seeds")
        diagnostics = report.get("diagnostics", {})
        val_seeds = diagnostics.get("validation_seeds", [])
        if (not isinstance(val_seeds, list)
                or any(type(s) is not int or not 0 <= s < 2**32 for s in val_seeds)
                or len(set(val_seeds)) != len(val_seeds)):
            raise ValueError("invalid validation seed metadata")
        if any(seed <= s < seed + episodes for s in val_seeds):
            raise ValueError("stress seeds overlap reported validation seeds")
        variant = report.get("training_variant", "baseline")
        divisor = reward_divisor(variant)
        if report.get("reward_divisor", 1) != divisor:
            raise ValueError("checkpoint reward divisor does not match variant")
        encoding = observation_encoding(variant)
        if report.get("observation_encoding", "raw_v1") != encoding:
            raise ValueError("checkpoint observation encoding does not match variant")
        config = Config(**report["config"])
        if set(report["config"]) != set(asdict(config)):
            raise ValueError("incomplete checkpoint configuration")
        actual_steps = report["actual_timesteps"]
        if type(actual_steps) is not int or actual_steps < 128:
            raise ValueError("invalid training timestep count")
        selection = report.get("checkpoint_selection", {"mode": "last",
                               "checkpoint_timesteps": actual_steps, "phase": "final"})
        chosen_steps = selection["checkpoint_timesteps"]
        if (selection["mode"] not in MODES or type(chosen_steps) is not int
                or not 0 < chosen_steps <= actual_steps
                or (selection["mode"] == "last" and chosen_steps != actual_steps)
                or (selection["mode"] == "validation_best" and not val_seeds)):
            raise ValueError("invalid checkpoint selection metadata")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("invalid checkpoint report metadata") from exc
    return config, {"train_seed": train_seed, "eval_seeds": eval_seeds,
                    "actual_timesteps": actual_steps, "validation_seeds": val_seeds,
                    "training_variant": variant, "reward_divisor": divisor,
                    "observation_encoding": encoding,
                    "checkpoint_selection": selection}


def _policy(model, encode) -> Callable:
    def predict(obs):
        action, _ = model.predict(encode(obs), deterministic=True)
        return int(action.item())
    return predict


def run_checkpoints(directories: dict[str, Path], *, episodes: int = 200,
                    seed: int = 200_000, service_target: float = 0.95,
                    bootstrap_samples: int = 1000) -> dict:
    """Load only trusted local model.zip files; SB3 serialization is not a sandbox."""
    if set(directories) != {"dqn", "ppo"}:
        raise ValueError("both DQN and PPO run directories are required")
    if (type(episodes) is not int or episodes < 2 or type(seed) is not int
            or seed < 0 or seed + episodes > 2**32 or not 0 <= service_target <= 1
            or type(bootstrap_samples) is not int or bootstrap_samples < 1):
        raise ValueError("invalid stress evaluation settings")
    metadata = {a: _load_metadata(Path(p), a, seed, episodes) for a, p in directories.items()}
    config = metadata["dqn"][0]
    if config != metadata["ppo"][0]:
        raise ValueError("checkpoints must have identical training configurations")

    import torch
    from stable_baselines3 import DQN, PPO
    from .gym_inventory import InventoryEnv

    torch.set_num_threads(1)
    environments = []
    provenance = {}
    policies = {}
    try:
        for algorithm, cls in (("dqn", DQN), ("ppo", PPO)):
            env = InventoryEnv(config, training_variant=metadata[algorithm][1]["training_variant"])
            environments.append(env)
            checkpoint = Path(directories[algorithm]) / "model.zip"
            with checkpoint.open("rb") as source:
                # Stream the hash rather than copying the full checkpoint in memory.
                digest = hashlib.sha256()
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
                source.seek(0)
                model = cls.load(source, device="cpu")
            if model.observation_space != env.observation_space or model.action_space != env.action_space:
                raise ValueError("checkpoint spaces do not match the reported training configuration")
            if model.num_timesteps != metadata[algorithm][1]["checkpoint_selection"]["checkpoint_timesteps"]:
                raise ValueError("checkpoint timestep does not match selection metadata")
            provenance[algorithm] = {**metadata[algorithm][1], "checkpoint_sha256": digest.hexdigest()}
            policies[algorithm] = _policy(model, env.encode)
        report = evaluate_stress(config, policies, episodes=episodes, seed=seed,
                                 service_target=service_target, bootstrap_samples=bootstrap_samples)
        report["checkpoints"] = provenance
        return report
    finally:
        for env in environments:
            env.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dqn", required=True, type=Path)
    parser.add_argument("--ppo", required=True, type=Path)
    parser.add_argument("--trusted-checkpoints", action="store_true", required=True,
                        help="confirm both model archives were produced locally and are trusted")
    parser.add_argument("--episodes", type=int, default=200)
    parser.add_argument("--seed", type=int, default=200_000)
    parser.add_argument("--service-target", type=float, default=0.95)
    parser.add_argument("--bootstrap-samples", type=int, default=1000)
    args = parser.parse_args()
    try:
        report = run_checkpoints({"dqn": args.dqn, "ppo": args.ppo}, episodes=args.episodes,
                                 seed=args.seed, service_target=args.service_target,
                                 bootstrap_samples=args.bootstrap_samples)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
