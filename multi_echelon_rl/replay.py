"""Solver-free evidence verification using an independent arrival calendar."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np

from .environment import Float, Int, demand_path
from .evaluation import intervals

ROOT = Path(__file__).resolve().parents[1]
WITHDRAWN = ROOT / "benchmark_results" / "multi_echelon_v1"
ARCHIVE = ROOT / "benchmark_results" / "multi_echelon_v2"
METHODS = ("installation", "echelon", "mpc", "immediate")


def read(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"expected a JSON object in {path.name}")
    return obj


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def trajectories(directory: Path, name: str, width: int) -> Int:
    header = "path,period,demand" if width == 1 else "path,period,q1,q2,q3"
    with (directory / name).open(encoding="utf-8") as handle:
        if handle.readline().strip() != header:
            raise ValueError(f"incorrect columns in {name}")
        rows = np.loadtxt(handle, dtype=np.int64, delimiter=",")
    np.testing.assert_array_equal(rows[:, 0], np.repeat(np.arange(2000, 2050), 200))
    np.testing.assert_array_equal(rows[:, 1], np.tile(np.arange(1, 201), 50))
    if rows.shape != (10000, width + 2) or np.any((rows[:, 2:] < 0) | (rows[:, 2:] > 20)):
        raise ValueError(f"invalid trajectory in {name}")
    return rows[:, 2:].reshape(50, 200, width)


def variability(orders: Int, demand: Int) -> tuple[Float, Float, Int]:
    obs = orders[:, 20:]
    var_demand = demand[:, 20:].var(axis=1)
    average = obs.mean(axis=1)
    bw = np.divide(obs.var(axis=1), var_demand[:, None], out=np.full(average.shape, np.nan),
                   where=var_demand[:, None] > 0)
    cv = np.divide(obs.std(axis=1), average, out=np.full(average.shape, np.nan), where=average > 0)
    return bw, cv, np.asarray(var_demand == 0, dtype=np.int64)


def physical_replay(demand: Int, orders: Int) -> tuple[Int, Int, Int]:
    """Return per-node path sums of ending stock, backlog and shipments."""
    batch, horizon = demand.shape
    calendar = np.zeros((horizon + 4, batch, 3), dtype=np.int64)
    calendar[:3, :, :2] = 10
    calendar[:4, :, 2] = 10
    onhand = np.full((batch, 3), 20)
    owed = np.zeros_like(onhand)
    stock_sum, backlog_sum, ship_sum = (np.zeros_like(owed) for _ in range(3))
    for t in range(horizon):
        onhand += calendar[t]
        owed[:, 0] += demand[:, t]
        owed[:, 1:] += 10 if t == 0 else orders[:, t - 1, :2]
        sent = np.minimum(onhand, owed)
        owed -= sent
        onhand -= sent
        calendar[t + 3, :, :2] += sent[:, 1:]
        calendar[t + 4, :, 2] += orders[:, t, 2]
        stock_sum += onhand
        backlog_sum += owed
        ship_sum += sent
    return stock_sum, backlog_sum, ship_sum


def gate_sources() -> list[Path]:
    modules = ("__init__", "__main__", "environment", "evaluation", "learning", "optimization", "replay",
               "study", "tuning")
    return [*(ROOT / "multi_echelon_rl" / f"{name}.py" for name in modules),
            ROOT / "docs" / "multi_echelon_protocol.md", ROOT / "docs" / "multi_echelon_protocol_amendment.md",
            ROOT / "tests" / "test_multi_echelon_rl.py"]


def verify(directory: Path = ARCHIVE) -> dict[str, object]:
    manifest = read(directory / "manifest.json")
    actual = {p.name: digest(p) for p in directory.iterdir() if p.name != "manifest.json"}
    if actual != manifest["sha256"]:
        raise ValueError("archive file set or SHA256 mismatch")
    sources = gate_sources()
    historical = directory.resolve() == WITHDRAWN
    if historical:
        if digest(directory / "manifest.json") != "12967eb971788418353d0c7444da8c6ff797bb5bfdc5bb20532f4750c0e6dee7":
            raise ValueError("withdrawn manifest differs from the original replay snapshot")
    elif {p.relative_to(ROOT).as_posix(): source_digest(p) for p in sources} != manifest["source_sha256"]:
        raise ValueError("source SHA256 mismatch")
    selection = read(directory / "selection.json")
    metrics = read(directory / "metrics.json")
    demand = trajectories(directory, "selection_demand.csv", 1)[:, :, 0]
    np.testing.assert_array_equal(selection["seeds"], np.arange(2000, 2050))
    np.testing.assert_array_equal(demand, np.stack([demand_path(s) for s in range(2000, 2050)]))
    training = np.stack([demand_path(s) for s in range(1000, 1200)])
    for name in ("installation", "echelon"):
        tuning = read(directory / f"{name}.json")
        np.testing.assert_allclose([tuning["demand_mean"], tuning["demand_sd"]], [training.mean(), training.std()])
        np.testing.assert_array_equal([tuning["zero_count"], tuning["twenty_count"], tuning["periods"]],
                                      [(training == 0).sum(), (training == 20).sum(), training.size])
        grid = np.loadtxt(directory / f"{name}_search.csv", dtype=np.int64, delimiter=",", skiprows=1)
        if len(grid) != tuning["evaluations"] or len(np.unique(grid[:, :3], axis=0)) != len(grid):
            raise ValueError("invalid target count")
        top = min(grid, key=lambda row: (row[3], row[:3].sum(), *row[:3]))
        np.testing.assert_array_equal(top[:3], tuning["target"])
        np.testing.assert_allclose(top[3] / 200, tuning["training_mean_cost"], rtol=0, atol=1e-10)
    bound = np.array(selection["lower"])
    if np.any(np.array(selection["lp"]) > bound + 1e-6) or np.any(bound <= 0):
        raise ValueError("invalid LP or integer bound")
    costs = {}
    for name in METHODS:
        orders = trajectories(directory, f"{name}_orders.csv", 3)
        stock, backlog, shipments = physical_replay(demand, orders)
        for key, quantity in (("stock", stock), ("backlog", backlog), ("shipments", shipments)):
            np.testing.assert_array_equal(quantity, metrics[name][key])
        cost = (stock + backlog).sum(axis=1)
        np.testing.assert_array_equal(cost, selection["costs"][name])
        if np.any(cost < bound - 1e-6):
            raise ValueError("replayed cost below bound")
        costs[name] = cost
        np.testing.assert_allclose([cost.mean(), np.mean((cost - bound) / bound)],
                                   [selection["mean_cost"][name], selection["mean_relative_gap"][name]], atol=1e-10)
        bw, cv, skipped = variability(orders, demand)
        for key, values in (("bw", bw), ("cv", cv)):
            np.testing.assert_allclose(values, np.array(metrics[name][key], dtype=float), equal_nan=True, atol=1e-12)
            valid = np.isfinite(values).sum(axis=0)
            mean = np.divide(np.nansum(values, axis=0), valid, out=np.full(3, np.nan), where=valid > 0)
            np.testing.assert_allclose(mean, np.array(metrics[name][f"mean_{key}"], dtype=float), equal_nan=True)
        np.testing.assert_array_equal(np.isnan(cv).sum(axis=0), metrics[name]["missing_cv"])
        if int(skipped.sum()) != metrics[name]["omitted_bw_paths"]:
            raise ValueError("incorrect omitted path count")
    best = min(("installation", "echelon"), key=lambda k: float(costs[k].mean()))
    effect = intervals((costs[best] - costs["mpc"]) / costs[best])
    np.testing.assert_allclose(effect, selection["improvement"], atol=1e-12)
    if selection["best_rule"] != best or selection["passed"] != (effect[1] >= 0.02):
        raise ValueError("gate decision mismatch")
    for name, key in (("echelon", "rule_difference"), ("immediate", "exploratory_immediate_difference")):
        np.testing.assert_allclose(intervals((costs[name] - costs["installation"]).astype(float)), selection[key])
    return {"verified": True, "selection_paths": 50, "policy_paths": 200, "gate_passed": selection["passed"],
            "sha256_files": len(actual), "source_files": 0 if historical else len(sources), "withdrawn": historical}
