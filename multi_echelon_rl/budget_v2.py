"""Time the registered design and freeze weights after the independent-learner gate."""
from __future__ import annotations

import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from .environment import demand_path
from .evaluation import simulate
from .learning_v2 import METHODS
from .optimization import hindsight, mpc
from .replay import read
from .replay_v2 import LL, freeze
from .training_v2 import ARCHIVE, fit, write_json


def require_gate() -> None:
    if not read(LL / "gate.json")["passed"]:
        raise ValueError("L-L gate failed")


def timing(directory: Path, beta: float, critic_rate: float, output_scale: float) -> None:
    require_gate()
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(fit, m, 0, 50_000, directory, beta, critic_rate, output_scale) for m in METHODS[1:]]
        seconds = [float(job.result()["seconds"]) for job in jobs]
    demand = demand_path(2000)
    start = time.perf_counter()
    costs, _ = simulate(demand[None], lambda s, t: mpc(s, 2000, t + 1, 200 - t, single_thread=True))
    mpc_seconds = time.perf_counter() - start
    start = time.perf_counter()
    bound, lp = hindsight(demand, single_thread=True)
    bound_seconds = time.perf_counter() - start
    if np.any(costs < bound - 1e-6):
        raise ArithmeticError("timing path below bound")
    evaluation = mpc_seconds * 100 / 4 * 1.2 + 50 * bound_seconds
    estimates = {str(n): sum(seconds) * 20 * n / 4 * 1.2 + evaluation for n in (10, 6)}
    write_json(directory / "budget.json", {"training_seconds": dict(zip(METHODS[1:], seconds, strict=True)),
               "mpc_seconds": mpc_seconds, "bound_seconds": bound_seconds, "cost": costs.tolist(),
               "bound": bound, "lp": lp, "evaluation_seconds": evaluation, "total_seconds": estimates})


def remaining(count: int, budget: dict[str, Any], beta: float, critic_rate: float, output_scale: float) -> None:
    require_gate()
    estimates = budget["total_seconds"]
    if count != (10 if estimates["10"] <= 28800 else 6) or estimates[str(count)] > 28800:
        raise ValueError("seed count outside registered budget")
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(fit, m, s, 1_000_000, ARCHIVE / "learning" / m, beta, critic_rate, output_scale)
                for s in range(count) for m in METHODS[1:]]
        for job in jobs:
            result = job.result()
            print(result["method"], result["seed"], result["seconds"], flush=True)
    for m in METHODS[1:]:
        freeze(ARCHIVE / "learning" / m)
