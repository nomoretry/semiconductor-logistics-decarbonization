"""Path and seed statistics for the frozen crossed evaluation."""
from __future__ import annotations

from typing import Any

import numpy as np

from .environment import Float, Int
from .replay import variability

RULES = ("installation", "echelon", "immediate", "mpc")
LEARNED = ("ippo", "mappo")


def mean_or_missing(values: Float) -> list[float | None]:
    return [float(v[np.isfinite(v)].mean()) if np.isfinite(v).any() else None for v in values.T]


def path_record(demand: Int, orders: Int, stock: Int, backlog: Int, shipments: Int) -> dict[str, Any]:
    bw, cv, omitted = variability(orders, demand)
    return {"cost": (stock + backlog).sum(axis=1).tolist(), "stock": stock.tolist(), "backlog": backlog.tolist(),
            "shipments": shipments.tolist(), "bw": [[float(v) if np.isfinite(v) else None for v in row] for row in bw],
            "cv": [[float(v) if np.isfinite(v) else None for v in row] for row in cv],
            "omitted_bw_paths": int(omitted.sum()), "missing_cv": np.isnan(cv).sum(axis=0).tolist()}


def summarize(records: dict[str, list[dict[str, Any]]], lower: Float, best: str) -> dict[str, Any]:
    costs = {name: np.array([s["cost"] for s in rows], dtype=float) for name, rows in records.items()}
    if np.any(lower <= 0):
        raise ValueError("nonpositive hindsight denominator")
    methods = {}
    for name, matrix in costs.items():
        if np.any(matrix < lower - 1e-6):
            raise ArithmeticError(f"{name} below hindsight")
        seed_costs = matrix.mean(axis=1)
        rows = records[name]
        methods[name] = {"mean_cost": float(matrix.mean()), "seed_mean_cost": seed_costs.tolist(),
                         "seed_sd": float(seed_costs.std(ddof=1)) if len(rows) > 1 else None,
                         "mean_relative_gap": float(((matrix - lower) / lower).mean()),
                         "mean_bw": mean_or_missing(np.array([s["bw"] for s in rows], dtype=float).reshape(-1, 3)),
                         "mean_cv": mean_or_missing(np.array([s["cv"] for s in rows], dtype=float).reshape(-1, 3)),
                         "missing_cv": np.sum([s["missing_cv"] for s in rows], axis=0).tolist(),
                         "omitted_bw_paths": rows[0]["omitted_bw_paths"]}
    rng = np.random.default_rng(20261203)
    path_draw = rng.integers(len(lower), size=(10000, len(lower)))
    sampled = {}
    for name in (*RULES, *LEARNED):
        matrix = costs[name]
        if name in LEARNED:
            seeds = rng.integers(len(matrix), size=(10000, len(matrix)))
            sampled[name] = matrix[seeds[:, :, None], path_draw[:, None, :]].mean(axis=(1, 2))
        else:
            sampled[name] = matrix[0, path_draw].mean(axis=1)
    pairs = [("echelon", "installation"), ("mappo", "ippo"), ("immediate", "installation"),
             *((name, baseline) for name in LEARNED for baseline in (best, "mpc"))]
    deltas = {}
    for a, b in pairs:
        interval = np.quantile(sampled[a] - sampled[b], [0.025, 0.975])
        deltas[f"{a}_minus_{b}"] = [float(costs[a].mean() - costs[b].mean()), *map(float, interval)]
    return {"methods": methods, "differences": deltas, "best_selection_rule": best,
            "mean_hindsight": float(lower.mean()), "bootstrap_replicates": 10000, "bootstrap_seed": 20261203}
