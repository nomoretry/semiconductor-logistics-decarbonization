"""Sparse two-stage MPC and perfect-information shipment-relaxation bounds."""
from __future__ import annotations

import warnings
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .environment import Int, State


@dataclass
class Model:
    costs: list[float] = field(default_factory=list)
    upper: list[float] = field(default_factory=list)
    integer: list[int] = field(default_factory=list)
    rows: list[int] = field(default_factory=list)
    cols: list[int] = field(default_factory=list)
    entries: list[float] = field(default_factory=list)
    lower_rows: list[float] = field(default_factory=list)
    upper_rows: list[float] = field(default_factory=list)

    def variable(self, upper: float, cost: float = 0, integer: bool = False) -> int:
        self.upper.append(upper)
        self.costs.append(cost)
        self.integer.append(int(integer))
        return len(self.upper) - 1

    def row(self, terms: Sequence[tuple[int, float]], low: float, high: float) -> None:
        row_number = len(self.lower_rows)
        for column, coefficient in terms:
            self.rows.append(row_number)
            self.cols.append(column)
            self.entries.append(coefficient)
        self.lower_rows.append(low)
        self.upper_rows.append(high)

    def solve(self, relax: bool = False, *, single_thread: bool = False) -> tuple[float, Int]:
        matrix = coo_matrix((self.entries, (self.rows, self.cols)),
                            shape=(len(self.lower_rows), len(self.upper))).tocsc()
        options = {"presolve": False, "mip_rel_gap": 0.0}
        if single_thread:
            options["threads"] = 1
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=r"Unrecognized options detected:.*threads",
                                    category=RuntimeWarning)
            result = milp(self.costs, integrality=None if relax else self.integer,
                          bounds=Bounds(0, self.upper),
                          constraints=LinearConstraint(matrix, self.lower_rows, self.upper_rows),
                          options=options)
        if not result.success:
            raise RuntimeError(f"HiGHS status {result.status}: {result.message}")
        return float(result.fun), np.rint(result.x).astype(np.int64)


def build(state: State, futures: Int, greedy_shipping: bool,
          integer_shipments: bool = False) -> tuple[Model, list[int]]:
    """Begin just after current service. Future row zero is next period's demand."""
    count, future_count = futures.shape
    lead = state.transit.shape[2]
    model = Model()
    first = [model.variable(20 if future_count else 0, integer=True) for _ in range(3)]
    physical_bound = int(state.stock.sum() + state.transit.sum() + 20 * (future_count + 1))
    backlog_bound = int(state.backlog.max() + 20 * (future_count + 1))
    for scenario in futures:
        orders = [first]
        dispatch: list[list[int]] = []
        last_stock: list[int] = []
        last_backlog: list[int] = []
        for t, demand in enumerate(scenario, 1):
            # All simulated orders are integer. With integral orders, mandatory service is integral by induction.
            shipped = [model.variable(physical_bound, integer=integer_shipments) for _ in range(3)]
            stock = [model.variable(physical_bound, 1 / count) for _ in range(3)]
            backlog = [model.variable(backlog_bound, 1 / count) for _ in range(3)]
            for i in range(3):
                inventory_flow = [(stock[i], 1), (shipped[i], 1)]
                order_flow = [(backlog[i], 1), (shipped[i], 1)]
                incoming = int(state.transit[0, i, t - 1]) if t <= lead else 0
                new_request = int(demand) if i == 0 else 0
                if i == 2 and t >= lead:
                    inventory_flow.append((orders[t - lead][2], -1))
                if i < 2 and t >= lead:
                    inventory_flow.append((dispatch[t - lead][i + 1], -1))
                if i:
                    order_flow.append((orders[t - 1][i - 1], -1))
                if t == 1:
                    incoming += int(state.stock[0, i])
                    new_request += int(state.backlog[0, i])
                else:
                    inventory_flow.append((last_stock[i], -1))
                    order_flow.append((last_backlog[i], -1))
                model.row(inventory_flow, incoming, incoming)
                model.row(order_flow, new_request, new_request)
                if greedy_shipping:
                    branch = model.variable(1, integer=True)
                    model.row([(stock[i], 1), (branch, -physical_bound)], -np.inf, 0)
                    model.row([(backlog[i], 1), (branch, backlog_bound)], -np.inf, backlog_bound)
            if t < future_count:
                orders.append([model.variable(20, integer=True) for _ in range(3)])
            last_stock, last_backlog = stock, backlog
            dispatch.append(shipped)
    return model, first


def hindsight(demand: Int, lead: int = 4, *, single_thread: bool = False) -> tuple[float, float]:
    # The relaxation includes period-one dispatch decisions, including service of existing internal requests.
    # A dummy preceding decision fixes the orders already in the initial state, with no associated period cost.
    state = State.initial(1, lead)
    state.transit[0, 2, -1] -= 10  # rebuilt from the fixed previous external order
    model, first = build(state, demand[None, :], greedy_shipping=False, integer_shipments=True)
    for index in first:
        model.row([(index, 1)], 10, 10)
    integer_cost, _ = model.solve(single_thread=single_thread)
    lp_cost, _ = model.solve(relax=True, single_thread=single_thread)
    if lp_cost > integer_cost + 1e-6:
        raise ArithmeticError("LP relaxation exceeds integer bound")
    return integer_cost, lp_cost


def scenarios(last_demand: int, path_seed: int, period: int, future: int) -> Int:
    rng = np.random.default_rng(np.random.SeedSequence([path_seed, period]))
    x = np.full(20, np.log(max(1, last_demand)))
    paths = np.empty((20, future), dtype=np.int64)
    for t in range(future):
        noise = rng.normal(size=20)
        jump = (rng.random(20) < 0.05) * 0.5 * rng.normal(size=20)
        x = x + 0.1 * (np.log(10.0) - x) + 0.12 * noise + jump
        paths[:, t] = np.clip(np.rint(np.exp(x)), 0, 20).astype(np.int64)
    return paths


def mpc(state: State, path_seed: int, period: int, remaining: int, *, single_thread: bool = False) -> Int:
    lead = state.transit.shape[2]
    future = min(lead + 2 * (lead - 1), remaining - 1)
    if not future:
        return np.zeros((1, 3), dtype=np.int64)
    paths = scenarios(int(state.history[0, -1]), path_seed, period, future)
    # For fixed orders, advance every possible shipment at one stage while keeping
    # other dispatches fixed. If its cumulative shipped volume rises by A(t),
    # both on-hand and backlog there fall by A(t). Downstream stock rises only
    # by A(t-lead+1). Over the horizon the saving exceeds the downstream charge
    # whenever any shipment was advanced. Apply upstream to downstream. Thus
    # an optimum serves greedily, and integral orders imply integral shipments.
    model, first = build(state, paths, greedy_shipping=False)
    _, solution = model.solve(single_thread=single_thread)
    return solution[first][None, :]
