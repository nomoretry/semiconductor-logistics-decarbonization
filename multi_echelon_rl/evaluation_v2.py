"""Evaluate the registered policies once after checking their frozen commits."""
from __future__ import annotations

import hashlib
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from .environment import Int, State, demand_path, rule
from .evaluation import save_orders
from .final_evaluation import check_bound, evaluate_paths
from .learning_v2 import METHODS, Policy
from .optimization import build, hindsight, mpc, scenarios
from .replay import ARCHIVE as SELECTION
from .replay import ROOT, read
from .replay_v2 import LL, check
from .summary_v2 import BASELINES, summarize
from .training_v2 import ARCHIVE, restore, write_json

TEST = ARCHIVE / "evaluation"


def fixed_scenarios(last_demand: int, seed: int, future: int) -> Int:
    return scenarios(last_demand, seed, 0, future)


def fixed_mpc(state: State, seed: int, remaining: int) -> Int:
    lead = state.transit.shape[2]
    future = min(lead + 2 * (lead - 1), remaining - 1)
    if future == 0:
        return np.zeros((1, 3), dtype=np.int64)
    paths = fixed_scenarios(int(state.history[0, -1]), seed, future)
    model, indices = build(state, paths, greedy_shipping=False)
    _, solution = model.solve(single_thread=True)
    return solution[indices][None, :]


def optimize(seed: int, demand: Int) -> tuple[float, float, Int, Int]:
    lower, lp = hindsight(demand, single_thread=True)
    original, record = evaluate_paths(demand[None], lambda s, t: mpc(s, seed, t + 1, 200 - t, single_thread=True))
    check_bound("mpc", record, np.array([lower]))
    fixed, record = evaluate_paths(demand[None], lambda s, t: fixed_mpc(s, seed, 200 - t))
    check_bound("mpc_fixed_noise", record, np.array([lower]))
    return lower, lp, original[0], fixed[0]


def check_commit(directory: Path, commit: str, expected: set[str]) -> None:
    check(directory)
    relative = directory.relative_to(ROOT).as_posix()
    manifest = read(directory / "manifest.json")["sha256"]
    if {name for name in manifest if name.endswith(".npz")} != expected:
        raise ValueError(f"checkpoint set differs in {directory.name}")
    for name in ("manifest.json", *sorted(expected)):
        raw = subprocess.check_output(["git", "show", f"{commit}:{relative}/{name}"], cwd=ROOT)
        if (raw != (directory / name).read_bytes()
                or (name in expected and hashlib.sha256(raw).hexdigest() != manifest[name])):
            raise ValueError(f"unfrozen {name}")


def run(gate_commit: str, weights_commit: str, count: int) -> None:
    if not read(LL / "gate.json")["passed"]:
        raise ValueError("L-L gate failed")
    for method in METHODS:
        n = 10 if method == "ll" else count
        check_commit(ARCHIVE / "learning" / method, gate_commit if method == "ll" else weights_commit,
                     {f"{method}_{s}.npz" for s in range(n)})
    TEST.mkdir(exist_ok=False)
    write_json(TEST / "design.json", {"gate_commit": gate_commit, "weights_commit": weights_commit,
                                     "first_path": 5000, "last_path": 5049, "other_seed_count": count})
    seeds = np.arange(5000, 5050)
    demand = np.stack([demand_path(int(s)) for s in seeds])
    matrix = np.column_stack((np.repeat(seeds, 200), np.tile(np.arange(1, 201), 50), demand.ravel()))
    np.savetxt(TEST / "demand.csv", matrix, fmt="%d", delimiter=",", header="path,period,demand", comments="")
    with ProcessPoolExecutor(max_workers=4) as pool:
        optimized = list(pool.map(optimize, map(int, seeds), demand))
    lower = np.array([r[0] for r in optimized])
    write_json(TEST / "bounds.json", {"lower": lower.tolist(), "lp": [r[1] for r in optimized]})
    records: dict[str, list[dict[str, Any]]] = {}
    for key in BASELINES:
        if key in ("installation", "echelon"):
            target = np.array(read(SELECTION / f"{key}.json")["target"])
            def decision(state: State, _t: int, v: Int = target, echelon: bool = key == "echelon") -> Int:
                return rule(state, v, echelon)
            orders, record = evaluate_paths(demand, decision)
        else:
            actions = np.stack([r[2] if key == "mpc" else r[3] for r in optimized])
            def from_trace(_s: State, t: int, data: Int = actions) -> Int:
                return data[:, t]
            orders, record = evaluate_paths(demand, from_trace)
        check_bound(key, record, lower)
        save_orders(TEST / f"{key}.csv", seeds, orders)
        records[key] = [record]
    for key in METHODS:
        records[key] = []
        for seed in range(10 if key == "ll" else count):
            policy = restore(ARCHIVE / "learning" / key / f"{key}_{seed}.npz")
            def learned(s: State, _t: int, model: Policy = policy) -> Int:
                return np.asarray(model.predict(s, False)[2].argmax(axis=2), dtype=np.int64)
            orders, record = evaluate_paths(demand, learned)
            check_bound(key, record, lower)
            save_orders(TEST / f"{key}_{seed}.csv", seeds, orders)
            records[key].append(record)
    write_json(TEST / "path_metrics.json", records)
    write_json(TEST / "summary.json", summarize(records, lower))
    if count == 6:
        write_json(TEST / "six_seed_summary.json", summarize({**records, "ll": records["ll"][:6]}, lower))
