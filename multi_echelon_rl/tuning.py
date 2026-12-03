"""Exhaustive integer target search with batched path evaluation."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import product

import numpy as np

from .environment import Int

Target = tuple[int, int, int]


def totals(targets: Int, demand: Int, echelon: bool) -> Int:
    """Specialization of the three-stage L=4 flows for many targets and paths."""
    # Net inventory encodes maximal service. Transit and supplier backlogs remain explicit.
    shape = (len(targets), len(demand))
    a, b, c = (np.full(shape, 20, dtype=np.int32) for _ in range(3))
    qa, qb, qc = (np.full(shape, 10, dtype=np.int32) for _ in range(3))
    inbound = [[np.full(shape, 10, dtype=np.int32) for _ in range(length)] for length in (3, 3, 4)]
    transit_a, transit_b, transit_c = (np.full(shape, v, dtype=np.int32) for v in (30, 30, 40))
    cost = np.zeros(shape, dtype=np.int32)
    sa, sb, sc = (targets[:, i, None].astype(np.int32) for i in range(3))
    for t, d in enumerate(demand.T):
        ai, bi, ci = t % 3, t % 3, t % 4
        ra, rb, rc = inbound[0][ai], inbound[1][bi], inbound[2][ci]
        # Shipments equal requests plus old backlog less new backlog.
        old_b = np.maximum(-b, 0)
        old_c = np.maximum(-c, 0)
        a = a + ra - d
        b = b + rb - qa
        c = c + rc - qb
        back_b, back_c = np.maximum(-b, 0), np.maximum(-c, 0)
        ship_b, ship_c = qa + old_b - back_b, qb + old_c - back_c
        transit_a += ship_b - ra
        transit_b += ship_c - rb
        transit_c -= rc
        pa = a + transit_a + back_b
        pb = b + transit_b + back_c
        pc = c + transit_c
        if echelon:
            pb = pb + pa
            pc = pc + pb
        qa, qb, qc = np.clip(sa - pa, 0, 20), np.clip(sb - pb, 0, 20), np.clip(sc - pc, 0, 20)
        inbound[0][ai], inbound[1][bi], inbound[2][ci] = ship_b, ship_c, qc
        transit_c += qc
        cost += np.abs(a) + np.abs(b) + np.abs(c)
    return np.asarray(cost.sum(axis=1), dtype=np.int64)


@dataclass
class Search:
    demand: Int
    echelon: bool
    cache: dict[Target, int] = field(default_factory=dict)
    upper: list[int] = field(default_factory=list)
    expansions: list[list[int]] = field(default_factory=list)

    def evaluate(self, points: Iterable[Target]) -> None:
        missing = sorted(set(points).difference(self.cache))
        if len(self.cache) + len(missing) > 50000:
            raise RuntimeError("target evaluation budget would be exceeded")
        for start in range(0, len(missing), 64):
            batch = missing[start:start + 64]
            scores = totals(np.array(batch), self.demand, self.echelon)
            self.cache.update((p, int(score)) for p, score in zip(batch, scores, strict=True))

    def rank(self, point: Target) -> tuple[int, int, Target]:
        return self.cache[point], sum(point), point

    def valid(self, point: Target) -> bool:
        return not self.echelon or point[0] <= point[1] <= point[2]

    def refine(self, point: Target) -> Target:
        while True:
            previous = point
            for i in range(3):
                options = []
                for value in range(max(0, point[i] - 6), min(self.upper[i], point[i] + 6) + 1):
                    v = list(point)
                    v[i] = value
                    neighbor = (v[0], v[1], v[2])
                    if self.valid(neighbor):
                        options.append(neighbor)
                self.evaluate(options)
                point = min(options, key=self.rank)
            if point == previous:
                return point

    def optimize(self) -> Target:
        self.upper = [60, 120, 180] if self.echelon else [120] * 3
        while True:
            ranges = [sorted({*range(0, limit + 1, 5), limit}) for limit in self.upper]
            grid = [(a, b, c) for a, b, c in product(*ranges) if self.valid((a, b, c))]
            self.evaluate(grid)
            leaders = sorted(grid, key=self.rank)[:3]
            best = min((self.refine(p) for p in leaders), key=self.rank)
            faces = [i for i in range(3) if best[i] in (0, self.upper[i])]
            if not faces:
                return best
            for i in faces:
                self.upper[i] = (3 * self.upper[i] + 1) // 2
            self.expansions.append(self.upper.copy())
