"""Batched, integer, work-conserving serial inventory dynamics."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Int = NDArray[np.int64]
Float = NDArray[np.float64]


def demand_path(seed: int, horizon: int = 200) -> Int:
    rng = np.random.default_rng(seed)
    mean = np.log(10.0)
    innovations = rng.normal(size=horizon - 1)
    jumps = rng.random(horizon - 1) < 0.05
    shocks = rng.normal(size=horizon - 1)
    x = np.empty(horizon)
    x[0] = mean
    for t in range(horizon - 1):
        x[t + 1] = x[t] + 0.1 * (mean - x[t]) + 0.12 * innovations[t] + jumps[t] * 0.5 * shocks[t]
    return np.asarray(np.clip(np.rint(np.exp(x)), 0, 20), dtype=np.int64)


@dataclass
class State:
    stock: Int
    backlog: Int
    transit: Int  # batch x stage x periods to receipt; internal links leave the last slot empty
    previous: Int
    history: Int

    @classmethod
    def initial(cls, batch: int = 1, lead: int = 4) -> State:
        if batch < 1 or lead < 2:
            raise ValueError("positive batch size and lead of at least two required")
        shape = (batch, 3)
        transit = np.full((*shape, lead), 10, dtype=np.int64)
        transit[:, :2, -1] = 0
        return cls(np.full(shape, 20), np.zeros(shape, dtype=np.int64), transit,
                   np.full(shape, 10), np.full((batch, 4), 10))

    def receive_and_serve(self, demand: Int) -> tuple[Int, Int]:
        arrivals = self.transit[:, :, 0].copy()
        self.transit[:, :, :-1] = self.transit[:, :, 1:]
        self.transit[:, :, -1] = 0
        requests = np.column_stack((demand, self.previous[:, :2]))
        due = self.backlog + requests
        available = self.stock + arrivals
        shipments = np.minimum(due, available)
        self.stock = available - shipments
        self.backlog = due - shipments
        self.transit[:, :2, -2] += shipments[:, 1:]
        self.history[:, :-1] = self.history[:, 1:]
        self.history[:, -1] = demand
        return arrivals, shipments

    def place(self, orders: Int) -> None:
        if orders.shape != self.stock.shape or orders.dtype.kind not in "iu" or np.any((orders < 0) | (orders > 20)):
            raise ValueError("expected three integer orders per path, each in [0,20]")
        self.previous = orders.copy()
        self.transit[:, 2, -1] += orders[:, 2]

    def supplier_backlog(self) -> Int:
        return np.column_stack((self.backlog[:, 1:], np.zeros(len(self.stock), dtype=np.int64)))

    def position(self, echelon: bool) -> Int:
        physical = self.stock + self.transit.sum(axis=2)
        if echelon:
            return np.asarray(physical.cumsum(axis=1) - self.backlog[:, :1] + self.supplier_backlog(), dtype=np.int64)
        return np.asarray(physical - self.backlog + self.supplier_backlog(), dtype=np.int64)

    def observations(self, shared: bool) -> Float:
        requests = np.column_stack((self.history[:, -1], self.previous[:, :2]))
        local = np.concatenate((self.stock[:, :, None], self.backlog[:, :, None], self.transit,
                                self.supplier_backlog()[:, :, None], requests[:, :, None]), axis=2)
        if shared:
            global_view = np.column_stack((local.reshape(len(local), -1), self.history))
            return np.repeat(global_view[:, None, :], 3, axis=1).astype(float)
        return local.astype(float)

    def cost(self) -> Int:
        return np.asarray((self.stock + self.backlog).sum(axis=1), dtype=np.int64)


def rule(state: State, targets: Int, echelon: bool, immediate: bool = False) -> Int:
    gaps = targets - state.position(echelon)
    if immediate:
        if echelon:
            raise ValueError("immediate order information is an installation-rule comparison")
        for stage in (1, 2):
            gaps[:, stage] += np.clip(gaps[:, stage - 1], 0, 20) - state.previous[:, stage - 1]
    return np.clip(gaps, 0, 20)
