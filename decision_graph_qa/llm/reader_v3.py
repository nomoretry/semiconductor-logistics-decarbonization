"""Read the printed SKU allowances and scenarios and solve the stated integer program."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .rules_v3 import SCENARIO_LABEL, SKU_RULES

Plan = list[list[list[int]]]
FIELDS = ("t", "public", "stock", "backlog", "arrivals", "served_old", "pipeline", "carbon_remaining",
          "capacity_by_sku", "carbon_by_sku", "history", "forecast")


@dataclass(frozen=True)
class Problem:
    state: dict[str, Any]
    demand: list[list[list[int]]]


def parse(text: str) -> Problem:
    prefix = SKU_RULES + "\n\n"
    if not text.startswith(prefix):
        raise ValueError("Missing SKU dispatch rules")
    state, scenarios, _ = text[len(prefix):].split("\n\n")
    fields = re.findall(r"^[^\n()]+ \((\w+)\) = (.+)$", state, re.MULTILINE)
    if tuple(name for name, _ in fields) != FIELDS or len(state.splitlines()) != len(fields):
        raise ValueError("Incorrect SKU dispatch fields")
    if not scenarios.startswith(SCENARIO_LABEL + " = "):
        raise ValueError("Missing demand scenarios")
    data = {key: json.loads(value) for key, value in fields}
    demands = json.loads(scenarios[len(SCENARIO_LABEL + " = "):])
    p = data["public"]
    h = min(p["horizon"], p["periods"] - data["t"])
    n, r = len(p["mass"]), len(p["lead"])
    if (np.shape(demands) != (p["scenarios"], h, n) or np.shape(data["capacity_by_sku"]) != (n, r)
            or np.shape(data["carbon_by_sku"]) != (n,)):
        raise ValueError("Inconsistent dimensions in SKU dispatch question")
    return Problem(data, demands)


def optimize(problem: Problem) -> tuple[Plan, float]:
    state = problem.state
    p, t = state["public"], state["t"]
    draws, h, n = np.shape(problem.demand)
    routes = len(p["lead"])
    # Dispatch columns followed by scenario-specific positive and negative inventory.
    dispatch = np.arange(h * n * routes).reshape(h, n, routes)
    inventory = len(dispatch.ravel()) + np.arange(draws * h * n).reshape(draws, h, n)
    shortage = inventory + inventory.size
    size = int(shortage.max()) + 1
    cost = np.zeros(size)
    upper = np.full(size, np.inf)
    rows: list[int] = []
    columns: list[int] = []
    values: list[float] = []
    lows: list[float] = []
    highs: list[float] = []

    def add(terms: list[tuple[int, float]], low: float, high: float) -> None:
        for column, value in terms:
            rows.append(len(lows))
            columns.append(column)
            values.append(value)
        lows.append(low)
        highs.append(high)

    for i, mass in enumerate(p["mass"]):
        emitted = []
        for u in range(h):
            for j, lead in enumerate(p["lead"]):
                col = int(dispatch[u, i, j])
                upper[col] = state["capacity_by_sku"][i][j] // mass if u + lead < h else 0
                emitted.append((col, mass * p["emissions"][j]))
                cost[col] = mass * (p["freight"][j] + p["emissions"][j] * p["carbon_price"])
        add(emitted, -np.inf, state["carbon_by_sku"][i] * h / (p["periods"] - t))
        for k, path in enumerate(problem.demand):
            for u in range(h):
                pos, neg = int(inventory[k, u, i]), int(shortage[k, u, i])
                cost[pos] = p["holding"][i] / draws
                rate = p["backlog"][i] + (p["terminal_backlog"][i] if t + u + 1 == p["periods"] else 0)
                cost[neg] = rate / draws
                terms = [(pos, 1.0), (neg, -1.0)]
                net = state["pipeline"][t + u][i] - path[u][i]
                if u:
                    terms.extend([(int(inventory[k, u - 1, i]), -1.0), (int(shortage[k, u - 1, i]), 1.0)])
                else:
                    net += state["stock"][i] - state["backlog"][i]
                terms.extend((int(dispatch[u - lead, i, j]), -1.0) for j, lead in enumerate(p["lead"]) if u >= lead)
                add(terms, net, net)
    matrix = coo_matrix((values, (rows, columns)), shape=(len(lows), size)).tocsc()
    result = milp(cost, integrality=np.r_[np.ones(dispatch.size), np.zeros(2 * inventory.size)],
                  bounds=Bounds(np.zeros(size), upper), constraints=LinearConstraint(matrix, lows, highs),
                  options={"presolve": False, "time_limit": 60.0, "mip_rel_gap": 0.0})
    if result.status != 0 or result.x is None:
        raise ValueError(f"SKU dispatch solve failed: {result.status} {result.message}")
    quantities = result.x[dispatch]
    rounded = np.rint(quantities)
    if np.max(np.abs(rounded - quantities)) > 1e-5:
        raise ValueError("Nonintegral dispatch")
    return rounded.astype(int).tolist(), float(result.fun)


def exact_cost(problem: Problem, plan: Plan) -> Fraction:
    state = problem.state
    p, t = state["public"], state["t"]
    h = len(problem.demand[0])
    cost = Fraction(0)
    for i, mass in enumerate(p["mass"]):
        emission = Fraction(0)
        for u in range(h):
            for j, lead in enumerate(p["lead"]):
                q = plan[u][i][j]
                kg = q * mass
                if type(q) is not int or q < 0 or kg > state["capacity_by_sku"][i][j] or (u + lead >= h and q):
                    raise ValueError("SKU route limit or arrival outside the window")
                co2 = kg * Fraction(str(p["emissions"][j]))
                emission += co2
                cost += kg * Fraction(str(p["freight"][j])) + co2 * Fraction(str(p["carbon_price"]))
        if emission > Fraction(str(state["carbon_by_sku"][i])) * h / (p["periods"] - t):
            raise ValueError("SKU emissions limit")
        for path in problem.demand:
            net = state["stock"][i] - state["backlog"][i]
            for u in range(h):
                net += state["pipeline"][t + u][i] - path[u][i]
                net += sum(plan[u - lead][i][j] for j, lead in enumerate(p["lead"]) if u >= lead)
                rate = Fraction(str(p["holding"][i] if net >= 0 else p["backlog"][i]))
                if net < 0 and t + u + 1 == p["periods"]:
                    rate += Fraction(str(p["terminal_backlog"][i]))
                cost += abs(net) * rate / len(problem.demand)
    return cost
