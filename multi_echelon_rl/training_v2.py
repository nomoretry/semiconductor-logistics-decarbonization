"""Train, diagnose, and restore policies without changing archived learners."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np

from .diagnostics_v2 import greedy, long_ev
from .environment import Float
from .final_replay import LEARNING
from .learning import Learner
from .learning_v2 import Policy
from .replay import ROOT
from .training import load_weights

ARCHIVE = ROOT / "benchmark_results" / "multi_echelon_marl_v2"


def write_json(path: Path, payload: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, indent=2, allow_nan=False)
        f.write("\n")


def save(path: Path, model: Policy, periods: int) -> None:
    arrays: dict[str, Any] = {"method": np.array(model.method), "seed": np.array(model.seed),
                              "periods": np.array(periods)}
    for role, nets, stats in (("actor", model.actors, model.actor_stats),
                              ("critic", model.critics, model.critic_stats)):
        for i, (net, stat) in enumerate(zip(nets, stats, strict=True)):
            for j, p in enumerate(net.params):
                arrays[f"{role}_{i}_{j}"] = p
            arrays[f"{role}_mean_{i}"] = stat.mean
            arrays[f"{role}_variance_{i}"] = stat.variance
            arrays[f"{role}_count_{i}"] = np.array(stat.count)
    arrays["mu"] = np.array([s.mu for s in model.scales])
    arrays["nu"] = np.array([s.nu for s in model.scales])
    if not all(np.isfinite(v).all() for k, v in arrays.items() if k != "method"):
        raise ValueError("nonfinite checkpoint")
    with path.open("xb") as f:
        np.savez_compressed(f, **arrays)


def restore(path: Path) -> Policy:
    with np.load(path, allow_pickle=False) as data:
        model = Policy(str(data["method"].item()), int(data["seed"].item()))
        for role, nets, stats in (("actor", model.actors, model.actor_stats),
                                  ("critic", model.critics, model.critic_stats)):
            for i, (net, stat) in enumerate(zip(nets, stats, strict=True)):
                for j, p in enumerate(net.params):
                    p[:] = data[f"{role}_{i}_{j}"]
                stat.mean[:] = data[f"{role}_mean_{i}"]
                stat.variance[:] = data[f"{role}_variance_{i}"]
                stat.count = int(data[f"{role}_count_{i}"].item())
        for i, scale in enumerate(model.scales):
            scale.mu, scale.nu = float(data["mu"][i]), float(data["nu"][i])
            scale.initialized = True
    return model


def point(model: Policy | Learner, seed: int, update: int, diagnostic: bool) -> dict[str, Any]:
    costs, saturation, always = greedy(model, range(4000, 4020))
    row: dict[str, Any] = {"update": update, "mean_cost": float(np.mean(costs)),
                           "saturation": saturation, "always_saturated": always}
    if diagnostic:
        row["ev"] = long_ev(model, seed)
    return row


def add_batch(row: dict[str, Any], ev: Float, entropy: Float) -> None:
    row.update(ev_batch=ev.tolist(), entropy=entropy.tolist())


def fit(method: str, seed: int, periods: int, directory: Path, beta: float = 0.01,
        critic_rate: float = 3e-4, output_scale: float = 1.0) -> dict[str, Any]:
    start = time.perf_counter()
    directory.mkdir(parents=True, exist_ok=True)
    prefix = directory / f"{method}_{seed}"
    if prefix.with_suffix(".json").exists() or prefix.with_suffix(".npz").exists():
        raise FileExistsError(prefix)
    model = Policy(method, seed, beta, critic_rate, output_scale)
    pilot = periods == 160_000
    episodes = periods // 200
    if episodes * 200 != periods or episodes < 1:
        raise ValueError("whole episodes required")
    if pilot:
        save(directory / "update_0.npz", model, 0)
    curve = [point(model, seed, 0, pilot)]
    trace = []
    for update, episode in enumerate(range(0, episodes, 8), 1):
        batch = model.collect(episode, min(8, episodes - episode))
        if update == 1:
            add_batch(curve[0], batch.ev, batch.entropy)
        factors = model.update(batch)
        if factors:
            trace.append(factors)
        if update % 50 == 0 or episode + 8 >= episodes:
            if pilot:
                save(directory / f"update_{update}.npz", model, update * 1600)
            row = point(model, seed, update, pilot)
            add_batch(row, batch.ev, batch.entropy)
            curve.append(row)
    if periods == 1_000_000:
        save(prefix.with_suffix(".npz"), model, periods)
    result = {"method": method, "seed": seed, "periods": periods, "beta": beta,
              "critic_rate": critic_rate, "initial_output_scale": output_scale, "curve": curve,
              "sequential_updates": trace, "seconds": time.perf_counter() - start}
    write_json(prefix.with_suffix(".json"), result)
    return result


def save_control(path: Path, learner: Learner, periods: int) -> None:
    policy = Policy("ll", 0)
    policy.actors, policy.critics = learner.actors, learner.critics
    policy.actor_stats = learner.stats
    policy.critic_stats = learner.stats
    save(path, policy, periods)


def controls(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    model = Learner(False, 0)
    save_control(directory / "original_0.npz", model, 0)
    curve = [point(model, 0, 0, True)]
    for update in range(1, 101):
        model.rollout_update((update - 1) * 8)
        if update % 50 == 0:
            save_control(directory / f"original_{update}.npz", model, update * 1600)
            curve.append(point(model, 0, update, True))
    write_json(directory / "original_pilot.json", {"curve": curve, "seconds": time.perf_counter() - start})
    frozen = {}
    for method in ("ippo", "mappo"):
        frozen[method] = [point(load_weights(LEARNING / "final" / f"{method}_{s}.npz"), s, 625, True)
                          for s in range(10)]
    write_json(directory / "original_final.json", frozen)
