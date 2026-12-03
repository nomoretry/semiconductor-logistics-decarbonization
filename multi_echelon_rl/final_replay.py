"""Verify training and independent evaluation from frozen files without a solver."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from .environment import Int, demand_path
from .final_summary import LEARNED, RULES, path_record, summarize
from .replay import ARCHIVE, ROOT, WITHDRAWN, digest, physical_replay, read, source_digest, verify

LEARNING = ROOT / "benchmark_results" / "multi_echelon_learning_v1"
FINAL = ROOT / "benchmark_results" / "multi_echelon_test_v1"


def hashes(directory: Path) -> dict[str, str]:
    return {p.relative_to(directory).as_posix(): digest(p) for p in sorted(directory.rglob("*"))
            if p.is_file() and p != directory / "manifest.json"}


def source_hashes(modules: tuple[str, ...]) -> dict[str, str]:
    return {f"multi_echelon_rl/{m}.py": source_digest(ROOT / "multi_echelon_rl" / f"{m}.py") for m in modules}


def validate_training() -> None:
    for method in LEARNED:
        for seed in range(10):
            prefix = LEARNING / "final" / f"{method}_{seed}"
            meta = read(prefix.with_suffix(".json"))
            if (meta["seed"], meta["method"]) != (seed, method):
                raise ValueError(f"training identity mismatch in {prefix.name}")
            if (meta["episodes"], meta["environment_periods"]) != (5000, 1_000_000):
                raise ValueError(f"training budget mismatch in {prefix.name}")
            curve = np.loadtxt(prefix.with_suffix(".csv"), delimiter=",", skiprows=1)
            np.testing.assert_array_equal(curve[:, 0], np.arange(1600, 1_000_001, 1600))
            if not np.isfinite(curve).all():
                raise ValueError("nonfinite training curve")
            with np.load(prefix.with_suffix(".npz"), allow_pickle=False) as data:
                shared = method == "mappo"
                if (data["shared"].item(), data["seed"].item()) != (shared, seed):
                    raise ValueError(f"checkpoint identity mismatch in {prefix.name}")
                if data["periods"].item() != 1_000_000:
                    raise ValueError(f"checkpoint budget mismatch in {prefix.name}")
                dim = 28 if shared else 8
                for i in range(3):
                    for field in ("mean", "variance"):
                        stat = data[f"{field}_{i}"]
                        if stat.shape != (dim,) or not np.isfinite(stat).all():
                            raise ValueError(f"invalid normalization statistics in {prefix.name}")
                    if np.any(data[f"variance_{i}"] < 0) or data[f"count_{i}"].item() != 1_000_000:
                        raise ValueError(f"invalid normalization variance or count in {prefix.name}")
                for role, count, outputs in (("actor", 3, 21), ("critic", 1 if shared else 3, 1)):
                    shapes = ((dim, 64), (64,), (64, 64), (64,), (64, outputs), (outputs,))
                    for i in range(count):
                        for j, shape in enumerate(shapes):
                            array = data[f"{role}_{i}_{j}"]
                            if array.shape != shape or not np.isfinite(array).all():
                                raise ValueError(f"invalid network parameter in {prefix.name}")


def freeze(directory: Path, modules: tuple[str, ...]) -> None:
    manifest = directory / "manifest.json"
    if manifest.exists():
        raise FileExistsError(manifest)
    data = {"sha256": hashes(directory), "source_sha256": source_hashes(modules)}
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def check_manifest(directory: Path, modules: tuple[str, ...]) -> None:
    item = read(directory / "manifest.json")
    if item["sha256"] != hashes(directory) or item["source_sha256"] != source_hashes(modules):
        raise ValueError(f"{directory.name} manifest mismatch")


def load_integer_csv(path: Path, header: str) -> Int:
    with path.open(encoding="utf-8") as handle:
        if handle.readline().strip() != header:
            raise ValueError(f"unexpected columns in {path.name}")
        return np.loadtxt(handle, delimiter=",", dtype=np.int64)


def read_orders(name: str) -> Int:
    learned = name in LEARNED
    header = ("training_seed," if learned else "") + "path,period,q1,q2,q3"
    rows = load_integer_csv(FINAL / f"{name}_orders.csv", header)
    count = 10 if learned else 1
    if learned:
        np.testing.assert_array_equal(rows[:, 0], np.repeat(np.arange(10), 10000))
        rows = rows[:, 1:]
    np.testing.assert_array_equal(rows[:, 0], np.tile(np.repeat(np.arange(3000, 3050), 200), count))
    np.testing.assert_array_equal(rows[:, 1], np.tile(np.arange(1, 201), count * 50))
    orders = rows[:, 2:].reshape(count, 50, 200, 3)
    if np.any((orders < 0) | (orders > 20)):
        raise ValueError("order outside registered bounds")
    return orders


def replay() -> dict[str, Any]:
    verify()
    validate_training()
    check_manifest(LEARNING, TRAINING_SOURCES)
    check_manifest(FINAL, EVALUATION_SOURCES)
    design = read(FINAL / "design.json")
    if design["weights_manifest"] != digest(LEARNING / "manifest.json"):
        raise ValueError("weights manifest differs from the evaluated manifest")
    if design["selection_manifest"] != digest(ARCHIVE / "manifest.json"):
        raise ValueError("selection manifest differs from the evaluated manifest")
    rows = load_integer_csv(FINAL / "demand.csv", "path,period,demand")
    np.testing.assert_array_equal(rows[:, 0], np.repeat(np.arange(3000, 3050), 200))
    np.testing.assert_array_equal(rows[:, 1], np.tile(np.arange(1, 201), 50))
    demand = rows[:, 2].reshape(50, 200)
    np.testing.assert_array_equal(demand, np.stack([demand_path(seed) for seed in range(3000, 3050)]))
    bounds = read(FINAL / "bounds.json")
    lower = np.array(bounds["lower"], dtype=float)
    if lower.shape != (50,) or not np.isfinite(lower).all() or np.any(np.asarray(bounds["lp"]) > lower + 1e-6):
        raise ValueError("invalid recorded bound")
    records: dict[str, list[dict[str, Any]]] = {}
    for name in (*RULES, *LEARNED):
        records[name] = []
        for orders in read_orders(name):
            stock, backlog, shipments = physical_replay(demand, orders)
            records[name].append(path_record(demand, orders, stock, backlog, shipments))
    if records != read(FINAL / "path_metrics.json"):
        raise ValueError("path-level physical or variability replay disagrees")
    best = read(ARCHIVE / "selection.json")["best_rule"]
    if summarize(records, lower, best) != read(FINAL / "summary.json"):
        raise ValueError("crossed seed/path bootstrap or summary mismatch")
    sizes = [p.stat().st_size for directory in (WITHDRAWN, ARCHIVE, LEARNING, FINAL)
             for p in directory.rglob("*") if p.is_file()]
    if max(sizes) > 5_000_000 or sum(sizes) > 20_000_000:
        raise ValueError(f"archive exceeds size limit: max={max(sizes)}, total={sum(sizes)}")
    return {"verified": True, "test_paths": 50, "weights": 20, "test_policy_paths": 1200,
            "total_bytes_including_withdrawn": sum(sizes), "largest_file_bytes": max(sizes)}


TRAINING_SOURCES = ("environment", "learning", "training")
EVALUATION_SOURCES = ("environment", "evaluation", "optimization", "learning", "training", "study", "replay",
                      "final_summary", "final_evaluation", "final_replay")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("freeze-weights", "freeze-evaluation", "verify"))
    action = parser.parse_args().action
    if action == "freeze-weights":
        validate_training()
        freeze(LEARNING, TRAINING_SOURCES)
    elif action == "freeze-evaluation":
        freeze(FINAL, EVALUATION_SOURCES)
    else:
        print(json.dumps(replay()))
