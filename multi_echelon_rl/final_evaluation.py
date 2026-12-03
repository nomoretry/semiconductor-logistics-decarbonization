"""One-shot evaluation of submitted weights on the registered independent paths."""
from __future__ import annotations

import argparse
import csv
import hashlib
import subprocess
from collections.abc import Callable
from multiprocessing import get_context
from typing import Any

import numpy as np

from .environment import Int, State, demand_path, rule
from .evaluation import save_orders
from .final_summary import LEARNED, path_record, summarize
from .optimization import hindsight, mpc
from .replay import ARCHIVE, ROOT, digest, read
from .study import write_json
from .training import load_weights

WEIGHTS = ROOT / "benchmark_results" / "multi_echelon_learning_v1"
TEST = ROOT / "benchmark_results" / "multi_echelon_test_v1"


def evaluate_paths(demand: Int, policy: Callable[[State, int], Int]) -> tuple[Int, dict[str, Any]]:
    batch, horizon = demand.shape
    state = State.initial(batch)
    stock, backlog, shipments = (np.zeros_like(state.stock) for _ in range(3))
    orders = np.empty((batch, horizon, 3), dtype=np.int64)
    for t in range(horizon):
        _, sent = state.receive_and_serve(demand[:, t])
        orders[:, t] = policy(state, t)
        state.place(orders[:, t])
        stock += state.stock
        backlog += state.backlog
        shipments += sent
    return orders, path_record(demand, orders, stock, backlog, shipments)


def optimization_path(job: tuple[int, Int]) -> tuple[Int, dict[str, Any], float, float]:
    seed, demand = job
    lower, lp = hindsight(demand, single_thread=True)
    orders, record = evaluate_paths(demand[None, :],
                                    lambda s, t: mpc(s, seed, t + 1, len(demand) - t, single_thread=True))
    if record["cost"][0] < lower - 1e-6:
        raise ArithmeticError(f"MPC below bound on {seed}")
    return orders[0], record, lower, lp


def check_bound(name: str, record: dict[str, Any], lower: np.ndarray[Any, Any]) -> None:
    if np.any(np.asarray(record["cost"]) < lower - 1e-6):
        raise ArithmeticError(f"{name} below a hindsight bound")


def run(weights_commit: str) -> None:
    # Check the immutable submitted manifest and each weight before generating any path.
    relative = WEIGHTS.relative_to(ROOT).as_posix()
    submitted = subprocess.check_output(["git", "show", f"{weights_commit}:{relative}/manifest.json"], cwd=ROOT)
    if submitted != (WEIGHTS / "manifest.json").read_bytes():
        raise ValueError("working weight manifest differs from the submitted version")
    manifest = read(WEIGHTS / "manifest.json")
    for name in LEARNED:
        for seed in range(10):
            key = f"final/{name}_{seed}.npz"
            committed = subprocess.check_output(["git", "show", f"{weights_commit}:{relative}/{key}"], cwd=ROOT)
            if digest(WEIGHTS / key) != manifest["sha256"][key] or hashlib.sha256(committed).hexdigest() != (
                manifest["sha256"][key]
            ):
                raise ValueError(f"unfrozen weight {key}")
    gate = read(ARCHIVE / "selection.json")
    if not gate["passed"]:
        raise ValueError("selection gate failed")
    TEST.mkdir(exist_ok=False)
    write_json(TEST / "design.json", {"weights_commit": weights_commit, "weights_manifest": digest(WEIGHTS /
               "manifest.json"), "selection_manifest": digest(ARCHIVE / "manifest.json"), "first_seed": 3000,
               "last_seed": 3049, "horizon": 200, "weights_per_method": 10})
    seeds = np.arange(3000, 3050)
    demand = np.stack([demand_path(int(seed)) for seed in seeds])
    with (TEST / "demand.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("path", "period", "demand"))
        for seed_id, path in zip(seeds, demand, strict=True):
            writer.writerows((seed_id, t, d) for t, d in enumerate(path, 1))
    with get_context("spawn").Pool(4) as pool:
        rows = list(pool.imap(optimization_path, zip(map(int, seeds), demand, strict=True)))
    lower = np.array([row[2] for row in rows])
    lp = np.array([row[3] for row in rows])
    write_json(TEST / "bounds.json", {"lower": lower.tolist(), "lp": lp.tolist()})
    save_orders(TEST / "mpc_orders.csv", seeds, np.stack([row[0] for row in rows]))
    mpc_records = [row[1] for row in rows]
    combined = {k: [r[k][0] for r in mpc_records] for k in ("cost", "stock", "backlog", "shipments", "bw", "cv")}
    packed: dict[str, Any] = dict(combined)
    packed["omitted_bw_paths"] = sum(r["omitted_bw_paths"] for r in mpc_records)
    packed["missing_cv"] = np.sum([r["missing_cv"] for r in mpc_records], axis=0).tolist()
    records: dict[str, list[dict[str, Any]]] = {"mpc": [packed]}
    for name in ("installation", "echelon", "immediate"):
        target = np.array(read(ARCHIVE / ("installation.json" if name == "immediate" else f"{name}.json"))["target"])

        def decide(s: State, _t: int, v: Int = target, key: str = name) -> Int:
            return rule(s, v, key == "echelon", key == "immediate")

        orders, record = evaluate_paths(demand, decide)
        check_bound(name, record, lower)
        save_orders(TEST / f"{name}_orders.csv", seeds, orders)
        records[name] = [record]
    for name in LEARNED:
        records[name] = []
        with (TEST / f"{name}_orders.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(("training_seed", "path", "period", "q1", "q2", "q3"))
            for training_seed in range(10):
                learner = load_weights(WEIGHTS / "final" / f"{name}_{training_seed}.npz")

                def greedy(s: State, _t: int, model: Callable[[State], Int] = learner.greedy) -> Int:
                    return model(s)

                orders, record = evaluate_paths(demand, greedy)
                check_bound(name, record, lower)
                records[name].append(record)
                for seed_id, trajectory in zip(seeds, orders, strict=True):
                    writer.writerows((training_seed, seed_id, t, *q) for t, q in enumerate(trajectory, 1))
    write_json(TEST / "path_metrics.json", records)
    write_json(TEST / "summary.json", summarize(records, lower, gate["best_rule"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("weights_commit")
    run(parser.parse_args().weights_commit)
