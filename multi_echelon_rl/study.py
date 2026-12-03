"""Tuning and selection-set experiments with replayable decisions."""
from __future__ import annotations

import csv
import json
import time
from functools import partial
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np

from .environment import Int, State, demand_path, rule
from .evaluation import intervals, save_orders, simulate
from .optimization import hindsight, mpc
from .tuning import Search


def write_json(path: Path, data: object) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object in {path.name}")
    return data


def tune(directory: Path, method: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    paths = np.stack([demand_path(seed) for seed in range(1000, 1200)])
    search = Search(paths, method == "echelon")
    target = search.optimize()
    ordered = sorted(search.cache)
    with (directory / f"{method}_search.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("target1", "target2", "target3", "total_cost_200_paths"))
        writer.writerows((*p, search.cache[p]) for p in ordered)
    write_json(directory / f"{method}.json", {
        "target": target, "training_mean_cost": search.cache[target] / len(paths),
        "evaluations": len(search.cache), "upper_bounds": search.upper, "expansions": search.expansions,
        "demand_mean": float(paths.mean()), "demand_sd": float(paths.std()),
        "zero_count": int((paths == 0).sum()), "twenty_count": int((paths == 20).sum()), "periods": paths.size,
        "elapsed_seconds": time.monotonic() - start,
    })


def solve_path(seed: int, scratch: Path) -> int:
    path = demand_path(seed)
    state = State.initial()
    orders = np.zeros((len(path), 3), dtype=np.int64)
    cost = 0
    start = time.monotonic()
    for t, d in enumerate(path):
        state.receive_and_serve(np.array([d]))
        orders[t] = mpc(state, seed, t + 1, len(path) - t, single_thread=True)[0]
        state.place(orders[t][None, :])
        cost += int(state.cost()[0])
        if (t + 1) % 20 == 0:
            print(f"path {seed}, MPC period {t + 1}, {time.monotonic() - start:.1f} s", flush=True)
    lower, lp = hindsight(path, single_thread=True)
    if cost < lower - 1e-6:
        raise ArithmeticError(f"MPC below bound on path {seed}")
    write_json(scratch / f"{seed}.json", {"orders": orders.tolist(), "cost": cost, "lower": lower, "lp": lp,
                                         "elapsed_seconds": time.monotonic() - start})
    return seed


def gate(directory: Path, scratch: Path, workers: int) -> None:
    if not 1 <= workers <= 4:
        raise ValueError("use one to four workers")
    scratch.mkdir(parents=True, exist_ok=True)
    seeds = np.arange(2000, 2050)
    paths = np.stack([demand_path(int(seed)) for seed in seeds])
    with get_context("spawn").Pool(workers) as pool:
        for seed in pool.imap_unordered(partial(solve_path, scratch=scratch), map(int, seeds)):
            print(f"completed selection path {seed}", flush=True)
    rows = [read_json(scratch / f"{seed}.json") for seed in seeds]
    mpc_orders = np.array([row["orders"] for row in rows])
    bound = np.array([row["lower"] for row in rows])
    costs: dict[str, Int] = {"mpc": np.array([row["cost"] for row in rows])}
    save_orders(directory / "mpc_orders.csv", seeds, mpc_orders)
    for name in ("installation", "echelon", "immediate"):
        target = np.array(read_json(directory / ("installation.json" if name == "immediate" else f"{name}.json"))
                          ["target"])
        def decide(s: State, _t: int, v: Int = target, key: str = name) -> Int:
            return rule(s, v, key == "echelon", key == "immediate")

        costs[name], orders = simulate(paths, decide)
        save_orders(directory / f"{name}_orders.csv", seeds, orders)
    for name, cost in costs.items():
        if np.any(cost < bound - 1e-6):
            raise ArithmeticError(f"{name} below a hindsight bound")
    best = min(("installation", "echelon"), key=lambda name: float(costs[name].mean()))
    improvement = intervals((costs[best] - costs["mpc"]) / costs[best])
    with (directory / "selection_demand.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("path", "period", "demand"))
        for path_id, path in zip(seeds, paths, strict=True):
            writer.writerows((path_id, t, d) for t, d in enumerate(path, 1))
    write_json(directory / "selection.json", {
        "seeds": seeds.tolist(), "costs": {k: v.tolist() for k, v in costs.items()},
        "lower": bound.tolist(), "lp": [row["lp"] for row in rows], "best_rule": best,
        "improvement": improvement, "passed": improvement[1] >= 0.02,
        "mean_cost": {k: float(v.mean()) for k, v in costs.items()},
        "mean_relative_gap": {k: float(np.mean((v - bound) / bound)) for k, v in costs.items()},
        "rule_difference": intervals((costs["echelon"] - costs["installation"]).astype(float)),
        "exploratory_immediate_difference": intervals((costs["immediate"] - costs["installation"]).astype(float)),
    })


def archive_selection(directory: Path) -> None:
    from .replay import METHODS, ROOT, digest, source_digest, trajectories

    paths = trajectories(directory, "selection_demand.csv", 1)[:, :, 0]
    metrics: dict[str, Any] = {}
    for name in METHODS:
        orders = trajectories(directory, f"{name}_orders.csv", 3)
        state = State.initial(len(paths))
        stock, owed, sent = (np.zeros_like(state.stock) for _ in range(3))
        for t in range(paths.shape[1]):
            _, shipments = state.receive_and_serve(paths[:, t])
            state.place(orders[:, t])
            stock += state.stock
            owed += state.backlog
            sent += shipments
        bw, cv = [], []
        skipped = 0
        for path, order in zip(paths[:, 20:], orders[:, 20:], strict=True):
            variance = float(np.var(path))
            skipped += int(variance == 0)
            bw.append([float(np.var(q)) / variance if variance else None for q in order.T])
            cv.append([float(np.std(q) / np.mean(q)) if np.any(q) else None for q in order.T])
        result: dict[str, Any] = {"stock": stock.tolist(), "backlog": owed.tolist(), "shipments": sent.tolist(),
                                  "bw": bw, "cv": cv, "omitted_bw_paths": skipped}
        for key in ("bw", "cv"):
            columns = list(zip(*result[key], strict=True))
            result[f"mean_{key}"] = [float(np.mean([x for x in col if x is not None]))
                                     if any(x is not None for x in col) else None for col in columns]
        result["missing_cv"] = [col.count(None) for col in zip(*cv, strict=True)]
        metrics[name] = result
    write_json(directory / "metrics.json", metrics)
    files = sorted(p for p in directory.iterdir() if p.name != "manifest.json")
    sources = [*sorted((ROOT / "multi_echelon_rl").glob("*.py")), ROOT / "docs" / "multi_echelon_protocol.md",
               ROOT / "docs" / "multi_echelon_protocol_amendment.md", ROOT / "tests" / "test_multi_echelon_rl.py"]
    write_json(directory / "manifest.json", {"sha256": {p.name: digest(p) for p in files},
               "source_sha256": {p.relative_to(ROOT).as_posix(): source_digest(p) for p in sources}})
    sizes = [p.stat().st_size for p in directory.iterdir()]
    if max(sizes) > 5_000_000 or sum(sizes) > 20_000_000:
        raise ValueError("evidence size limit exceeded")
