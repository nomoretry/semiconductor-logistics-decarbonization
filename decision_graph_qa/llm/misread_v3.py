"""Solve three registered alternative readings using only the printed I5 problem."""
from __future__ import annotations

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .reader_v3 import Problem, parse

READINGS = ("i", "ii", "iii")
Action = list[list[int]]


def solve(problem: Problem, reading: str, first: Action | None = None) -> tuple[Action, float] | None:
    if reading not in READINGS:
        raise ValueError(f"Unknown I5 reading: {reading}")
    state = problem.state
    p, t = state["public"], state["t"]
    s, h, n = np.shape(problem.demand)
    r = len(p["lead"])
    if first is not None and (len(first) != n or any(not isinstance(row, list) or len(row) != r
                              or any(type(q) is not int or q < 0 for q in row) for row in first)):
        return None
    qidx = np.arange(h * n * r).reshape(h, n, r)
    pos = np.arange(s * h * n).reshape(s, h, n) + qidx.size
    neg = pos + pos.size
    base = int(neg.max()) + 1
    size = base + (qidx.size if reading == "i" else 0)
    cost, lower = np.zeros(size), np.zeros(size)
    upper = np.full(size, np.inf)
    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []
    lows: list[float] = []
    highs: list[float] = []

    def add(terms: list[tuple[int, float]], lo: float, hi: float) -> None:
        for column, value in terms:
            rows.append(len(lows))
            cols.append(column)
            vals.append(value)
        lows.append(lo)
        highs.append(hi)

    all_emissions: list[tuple[int, float]] = []
    for i, mass in enumerate(p["mass"]):
        own = []
        for u in range(h):
            for j, lead in enumerate(p["lead"]):
                col = int(qidx[u, i, j])
                upper[col] = p["capacity"][j] // mass if u + lead < h else 0
                if reading == "ii":
                    upper[col] = min(upper[col], state["capacity_by_sku"][i][j] // mass)
                if first is not None and u == 0:
                    if first[i][j] > upper[col]:
                        return None
                    lower[col] = upper[col] = first[i][j]
                if reading == "i":
                    add([(col, mass), (base + col, -1.0)], -np.inf, state["capacity_by_sku"][i][j])
                own.append((col, mass * p["emissions"][j]))
                cost[col] = mass * (p["freight"][j] + p["emissions"][j] * p["carbon_price"])
        if reading != "iii":
            budget = state["carbon_by_sku"][i]
            add(own, -np.inf, budget if reading == "ii" else budget * h / (p["periods"] - t))
        all_emissions.extend(own)
        for k, path in enumerate(problem.demand):
            net = state["stock"][i] - state["backlog"][i]
            for u in range(h):
                net += state["pipeline"][t + u][i] - path[u][i]
                positive, negative = int(pos[k, u, i]), int(neg[k, u, i])
                cost[positive] = p["holding"][i] / s
                cost[negative] = (p["backlog"][i] + (p["terminal_backlog"][i] if t+u+1 == p["periods"] else 0)) / s
                terms = [(positive, 1.0), (negative, -1.0)]
                terms.extend((int(qidx[v, i, j]), -1.0) for j, lead in enumerate(p["lead"]) for v in range(u-lead+1))
                add(terms, net, net)
    if reading == "iii":
        add(all_emissions, -np.inf, state["carbon_remaining"] * h / (p["periods"] - t))
    for u in range(h):
        for j, cap in enumerate(p["capacity"]):
            if reading == "i":
                remainder = cap - sum(row[j] for row in state["capacity_by_sku"])
                add([(base + int(qidx[u, i, j]), 1.0) for i in range(n)], -np.inf, remainder)
            if reading == "iii":
                add([(int(qidx[u, i, j]), p["mass"][i]) for i in range(n)], -np.inf, cap)
    matrix = coo_matrix((vals, (rows, cols)), shape=(len(lows), size)).tocsc()
    result = milp(cost, integrality=np.r_[np.ones(qidx.size), np.zeros(size - qidx.size)],
                  bounds=Bounds(lower, upper), constraints=LinearConstraint(matrix, lows, highs),
                  options={"presolve": False, "time_limit": 60.0, "mip_rel_gap": 0.0})
    if result.status == 2 and first is not None:
        return None
    if result.status != 0 or result.x is None:
        raise ValueError(f"I5 reading {reading} solve failed: {result.status} {result.message}")
    units = result.x[qidx]
    rounded = np.rint(units)
    if np.max(np.abs(units - rounded)) > 1e-5:
        raise ValueError("Nonintegral dispatch in I5 alternative reading")
    return rounded[0].astype(int).tolist(), float(result.fun)


def optima(problem: Problem) -> dict[str, tuple[Action, float]]:
    result = {}
    for reading in READINGS:
        free = solve(problem, reading)
        if free is None:
            raise ValueError(f"Unrestricted reading {reading} infeasible")
        result[reading] = free
    return result


def consistent(problem: Problem, action: Action, alternatives: dict[str, tuple[Action, float]]) -> list[str]:
    matches = []
    for reading, (_, best) in alternatives.items():
        fixed = solve(problem, reading, action)
        tol = 1e-7 + 1e-6 * abs(best)
        if fixed is not None and fixed[1] < best - tol:
            raise ValueError("Fixed action improves on its reading's optimum")
        if fixed is not None and fixed[1] <= best + tol:
            matches.append(reading)
    return matches


def attribute(text: str, action: Action, stated_optimal: bool) -> list[str]:
    if stated_optimal or not isinstance(action, list):
        return []
    problem = parse(text)
    return consistent(problem, action, optima(problem))
