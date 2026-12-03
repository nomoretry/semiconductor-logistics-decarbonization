"""Fit final policies on training paths and restore frozen NumPy checkpoints."""
from __future__ import annotations

import argparse
import csv
import json
import time
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from .environment import State
from .learning import Learner


def load_weights(path: Path) -> Learner:
    with np.load(path, allow_pickle=False) as data:
        learner = Learner(bool(data["shared"].item()), int(data["seed"].item()))
        for kind, networks in (("actor", learner.actors), ("critic", learner.critics)):
            for i, net in enumerate(networks):
                for j, parameter in enumerate(net.params):
                    parameter[:] = data[f"{kind}_{i}_{j}"]
        for i, stat in enumerate(learner.stats):
            stat.mean[:] = data[f"mean_{i}"]
            stat.variance[:] = data[f"variance_{i}"]
            stat.count = int(data[f"count_{i}"].item())
    return learner


def fit(job: tuple[str, int, int, Path]) -> tuple[str, float]:
    method, seed, periods, directory = job
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{method}_{seed}"
    summary = directory / f"{name}.json"
    if summary.exists():
        raise FileExistsError(summary)
    start = time.perf_counter()
    learner = Learner(method == "mappo", seed)
    episodes = periods // 200
    curve = directory / f"{name}.csv"
    with curve.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("environment_periods", "mean_episode_cost"))
        for episode in range(0, episodes, 8):
            batch = min(8, episodes - episode)
            mean_cost = learner.rollout_update(episode, batch=batch)
            if not np.isfinite(mean_cost):
                raise ValueError(f"nonfinite training cost in {name}")
            writer.writerow(((episode + batch) * 200, mean_cost))
            if (episode // 8) % 25 == 0:
                handle.flush()
    if periods == 1_000_000:
        arrays = {"shared": np.array(learner.shared), "seed": np.array(seed), "periods": np.array(periods)}
        for kind, networks in (("actor", learner.actors), ("critic", learner.critics)):
            for i, net in enumerate(networks):
                for j, parameter in enumerate(net.params):
                    arrays[f"{kind}_{i}_{j}"] = parameter
        for i, stat in enumerate(learner.stats):
            arrays[f"mean_{i}"] = stat.mean
            arrays[f"variance_{i}"] = stat.variance
            arrays[f"count_{i}"] = np.array(stat.count)
        if not all(np.isfinite(v).all() for v in arrays.values()):
            raise ValueError(f"nonfinite final weight or moment in {name}")
        temporary = directory / f"{name}.tmp.npz"
        np.savez_compressed(temporary, allow_pickle=False, **arrays)
        restored = load_weights(temporary)
        state = State.initial()
        state.receive_and_serve(np.array([10]))
        np.testing.assert_array_equal(restored.greedy(state), learner.greedy(state))
        temporary.replace(directory / f"{name}.npz")
    elapsed = time.perf_counter() - start
    summary.write_text(json.dumps({"method": method, "seed": seed, "environment_periods": periods,
                                  "episodes": episodes, "elapsed_seconds": elapsed}, indent=2) + "\n", encoding="utf-8")
    return name, elapsed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("pilot", "train"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    pilot = args.phase == "pilot"
    periods = 50_000 if pilot else 1_000_000
    jobs = [(method, seed, periods, args.directory) for seed in range(1 if pilot else 10)
            for method in ("ippo", "mappo")]
    with get_context("spawn").Pool(2 if pilot else 4) as pool:
        for name, elapsed in pool.imap_unordered(fit, jobs):
            print(f"{name} {periods} environment periods, {elapsed:.3f} seconds", flush=True)


if __name__ == "__main__":
    main()
