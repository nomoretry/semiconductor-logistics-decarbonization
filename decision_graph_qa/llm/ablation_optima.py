"""Enumerate or constrain the first action in the registered substituted planning problems."""
from __future__ import annotations

from itertools import islice, product

from ..ablation import split_by_sku, substitute
from ..planner import Model, Record, Row, Schedule, feasible_plan, scenarios, tolerance
from .data import LlmError

Action = list[list[int]]
LIMIT = 64


def models(obs: Record, arm: str) -> list[Model]:
    if arm == "I5":
        demands = scenarios(obs)
        return [Model(own, demands[:, :, i:i + 1]) for i, own in enumerate(split_by_sku(obs))]
    altered = substitute(obs, arm)
    return [Model(altered, scenarios(altered))]


def optimum(model: Model) -> Schedule:
    plan = model.optimize("ablation_reference")
    if plan is None:
        raise LlmError("Substituted problem is infeasible")
    return plan


def combine(plans: list[Schedule]) -> Schedule:
    if len(plans) == 1:
        return plans[0]
    return [[sku[0] for sku in period] for period in zip(*plans, strict=True)]


def fixed_cost(problems: list[Model], action: Action) -> float | None:
    if not isinstance(action, list) or len(action) != sum(model.n for model in problems):
        return None
    cost = 0.0
    start = 0
    for model in problems:
        own = action[start:start + model.n]
        start += model.n
        if not feasible_plan(model.obs, [own], first=True):
            return None
        rows: tuple[Row, ...] = tuple(({k: 1.0}, q, q) for k, q in enumerate(v for row in own for v in row))
        fixed = model.optimize("fixed_dispatch", rows)
        if fixed is None:
            raise LlmError("Feasible fixed dispatch has no completion")
        cost += model.value(fixed)
    return cost


def enumerate_actions(model: Model, first: Schedule) -> list[Action]:
    best = model.value(first)
    found: list[Action] = []
    cuts: list[Row] = []
    binaries = 0
    plan: Schedule | None = first
    while plan is not None and model.value(plan) <= best + tolerance(best):
        action = plan[0]
        if action in found or model.value(plan) < best - tolerance(best):
            raise LlmError("Excluded dispatch returned or reference optimum contradicted")
        found.append(action)
        if len(found) == LIMIT:
            break
        new, count = model.exclude(action)
        for terms, lo, hi in new:
            shifted = {k + binaries if k >= model.size else k: w for k, w in terms.items()}
            cuts.append((shifted, lo, hi))
        binaries += count
        plan = model.optimize("enumerate_dispatch", tuple(cuts), binaries=binaries)
    return found


def ties(problems: list[Model], plans: list[Schedule]) -> list[Action]:
    parts = [enumerate_actions(model, ref) for model, ref in zip(problems, plans, strict=True)]
    return sorted([row for action in selection for row in action] for selection in islice(product(*parts), LIMIT))
