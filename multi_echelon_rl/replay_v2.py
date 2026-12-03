"""Solver-free gate replay and evidence checks for independent learners."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from .diagnostics_v2 import greedy, long_ev
from .environment import demand_path
from .final_replay import LEARNING, hashes, load_integer_csv, source_hashes
from .final_summary import path_record
from .learning_v2 import METHODS
from .replay import ROOT, physical_replay, read
from .summary_v2 import BASELINES, summarize
from .training import load_weights
from .training_v2 import ARCHIVE, point, restore, write_json

LL = ARCHIVE / "learning" / "ll"
SOURCES = ("environment", "evaluation", "optimization", "learning", "training", "replay",
           "final_replay", "final_summary", "final_evaluation", "study", "tuning", "__init__")


def source_map() -> dict[str, str]:
    modules = {p.stem for p in (ROOT / "multi_echelon_rl").glob("*_v2.py")}
    return source_hashes(tuple(sorted(set(SOURCES) | modules)))


def freeze(directory: Path) -> None:
    write_json(directory / "manifest.json", {"sha256": hashes(directory), "source_sha256": source_map()})


def gate() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for seed in range(10):
        path = LL / f"ll_{seed}.npz"
        model = restore(path)
        with np.load(path, allow_pickle=False) as data:
            if model.method != "ll" or model.seed != seed or data["periods"].item() != 1_000_000:
                raise ValueError(f"unexpected registered identity or budget in {path.name}")
        costs, _, _ = greedy(model, range(2000, 2050))
        _, sat, always = greedy(model, range(4000, 4020))
        rows.append({"seed": seed, "costs": costs, "mean_cost": float(np.mean(costs)), "saturation": sat,
                     "always_saturated": always, "ev": long_ev(model, seed)})
    successes = sum(float(r["mean_cost"]) <= 9731.37 for r in rows)
    saturation = float(np.median([r["saturation"] for r in rows]))
    ev = float(np.median([r["ev"] for r in rows]))
    return {"rows": rows, "cost_pass_count": successes, "median_saturation": saturation, "median_ev": ev,
            "passed": successes >= 8 and saturation < 0.5 and ev > 0.3}


def check(directory: Path) -> None:
    manifest = read(directory / "manifest.json")
    current = source_map()
    if hashes(directory) != manifest["sha256"] or current != manifest["source_sha256"]:
        raise ValueError(f"manifest mismatch in {directory.name}")


def verify_gate() -> dict[str, Any]:
    check(LL)
    result = gate()
    if result != read(LL / "gate.json"):
        raise ValueError("gate replay differs")
    return {k: v for k, v in result.items() if k != "rows"}

def verify() -> dict[str, Any]:
    pilot_directory = ARCHIVE / "pilot"
    check(pilot_directory)
    for trial in sorted(pilot_directory.glob("*/ll_0.json")):
        for row in read(trial)["curve"]:
            update = row["update"]
            model = restore(trial.parent / f"update_{update}.npz")
            expected = point(model, 0, update, True)
            if any(row[k] != v for k, v in expected.items()):
                raise ValueError(f"pilot diagnostic differs at {trial.parent.name}, update {update}")
    controls = pilot_directory / "controls"
    for row in read(controls / "original_pilot.json")["curve"]:
        update = row["update"]
        if point(restore(controls / f"original_{update}.npz"), 0, update, True) != row:
            raise ValueError(f"original pilot diagnostic differs at update {update}")
    for method, rows in read(controls / "original_final.json").items():
        for seed, row in enumerate(rows):
            old = load_weights(LEARNING / "final" / f"{method}_{seed}.npz")
            if point(old, seed, 625, True) != row:
                raise ValueError(f"original frozen diagnostic differs for {method} {seed}")
    sizes = [p.stat().st_size for p in ARCHIVE.rglob("*") if p.is_file()]
    if not sizes or max(sizes) > 5_000_000 or sum(sizes) > 40_000_000:
        raise ValueError("archive size outside registered limits")
    if not (LL / "manifest.json").is_file():
        return {"pilot_verified": True, "gate_evaluated": False}
    result = verify_gate()
    if not result["passed"]:
        return result
    directory = ARCHIVE / "evaluation"
    check(directory)
    design = read(directory / "design.json")
    count = design["other_seed_count"]
    rows = load_integer_csv(directory / "demand.csv", "path,period,demand")
    paths = np.arange(5000, 5050)
    identifiers = np.column_stack((np.repeat(paths, 200), np.tile(np.arange(1, 201), 50)))
    np.testing.assert_array_equal(rows[:, :2], identifiers)
    demand = rows[:, 2].reshape(50, 200)
    np.testing.assert_array_equal(demand, np.stack([demand_path(int(s)) for s in paths]))
    bounds = read(directory / "bounds.json")
    lower = np.array(bounds["lower"])
    lp = np.array(bounds["lp"])
    if lp.shape != (50,) or not np.isfinite(lp).all() or np.any(lp > lower + 1e-6):
        raise ValueError("invalid recorded LP bound")
    records: dict[str, list[dict[str, Any]]] = {}
    for key in (*METHODS, *BASELINES):
        if key in METHODS:
            check(ARCHIVE / "learning" / key)
        names = ([f"{key}_{s}" for s in range(10 if key == "ll" else count)] if key in METHODS else [key])
        records[key] = []
        for name in names:
            data = load_integer_csv(directory / f"{name}.csv", "path,period,q1,q2,q3")
            np.testing.assert_array_equal(data[:, :2], identifiers)
            orders = data[:, 2:].reshape(50, 200, 3)
            if np.any((orders < 0) | (orders > 20)):
                raise ValueError(f"invalid order in {name}")
            records[key].append(path_record(demand, orders, *physical_replay(demand, orders)))
    if (records != read(directory / "path_metrics.json")
            or summarize(records, lower) != read(directory / "summary.json")):
        raise ValueError("independent test replay differs")
    if count == 6:
        sensitivity = summarize({**records, "ll": records["ll"][:6]}, lower)
        if sensitivity != read(directory / "six_seed_summary.json"):
            raise ValueError("six-seed sensitivity differs")
    return {"gate": result, "test_paths": 50, "verified": True, "bytes": sum(sizes)}
