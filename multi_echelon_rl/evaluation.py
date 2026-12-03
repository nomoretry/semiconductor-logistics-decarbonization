"""Path evaluation, integer trajectory I/O and paired uncertainty."""
from __future__ import annotations

import csv
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .environment import Float, Int, State

Policy = Callable[[State, int], Int]


def simulate(demands: Int, policy: Policy, lead: int = 4) -> tuple[Int, Int]:
    batch, horizon = demands.shape
    state = State.initial(batch, lead)
    orders = np.empty((batch, horizon, 3), dtype=np.int64)
    costs = np.zeros(batch, dtype=np.int64)
    for t in range(horizon):
        state.receive_and_serve(demands[:, t])
        orders[:, t] = policy(state, t)
        state.place(orders[:, t])
        costs += state.cost()
    return costs, orders


def save_orders(path: Path, seeds: Int, orders: Int) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("path", "period", "q1", "q2", "q3"))
        for seed, trajectory in zip(seeds, orders, strict=True):
            for t, row in enumerate(trajectory, 1):
                writer.writerow((seed, t, *row))


def intervals(values: Float) -> tuple[float, float, float]:
    rng = np.random.default_rng(20261203)
    indices = rng.integers(len(values), size=(10000, len(values)))
    low, high = np.quantile(values[indices].mean(axis=1), [0.025, 0.975])
    return float(values.mean()), float(low), float(high)
