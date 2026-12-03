"""Crossed uncertainty for the factorial design using common evaluation paths."""
from __future__ import annotations

from typing import Any

import numpy as np

from .environment import Float
from .final_summary import mean_or_missing
from .learning_v2 import METHODS

BASELINES = ("installation", "echelon", "mpc", "mpc_fixed_noise")


def summarize(records: dict[str, list[dict[str, Any]]], lower: Float) -> dict[str, Any]:
    matrices = {key: np.asarray([row["cost"] for row in rows], dtype=float) for key, rows in records.items()}
    if lower.shape != (50,) or not np.isfinite(lower).all():
        raise ValueError("invalid lower bounds")
    rng = np.random.default_rng(20261203)
    paths = rng.integers(50, size=(10000, 50))
    sampled = {}
    stats = {}
    for key in (*METHODS, *BASELINES):
        costs = matrices[key]
        if np.any(costs < lower - 1e-6):
            raise ArithmeticError(f"{key} below hindsight bound")
        if key in METHODS:
            n = len(costs)
            seeds = rng.integers(n, size=(10000, n))
            sampled[key] = costs[seeds[:, :, None], paths[:, None, :]].mean(axis=(1, 2))
        else:
            sampled[key] = costs[0, paths].mean(axis=1)
        means = costs.mean(axis=1)
        rows = records[key]
        stats[key] = {"mean_cost": float(costs.mean()), "seed_costs": means.tolist(),
                      "seed_sd": float(means.std(ddof=1)) if len(means) > 1 else None,
                      "bullwhip": mean_or_missing(np.array([r["bw"] for r in rows], dtype=float).reshape(-1, 3)),
                      "cv": mean_or_missing(np.array([r["cv"] for r in rows], dtype=float).reshape(-1, 3))}
    pairs = [("sl", "ll"), ("sc", "lc"), ("lc", "ll"), ("sc", "sl"), ("happo", "lc")]
    for key in METHODS:
        pairs.extend(((key, "echelon" if key in ("sl", "sc") else "installation"), (key, "mpc")))
    contrasts = {}
    for a, b in pairs:
        interval = np.quantile(sampled[a] - sampled[b], [0.025, 0.975])
        contrasts[f"{a}_minus_{b}"] = [float(matrices[a].mean() - matrices[b].mean()), *interval.tolist()]
    return {"methods": stats, "contrasts": contrasts, "mean_hindsight": float(lower.mean())}
