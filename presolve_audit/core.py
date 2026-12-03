"""Instrumentation and comparisons for the static presolve study."""
import hashlib
import json
import math
import os
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "benchmark_results/presolve_audit_v1"
SPEC = ROOT / "benchmarks/presolve_audit_v1/protocol.json"
PLAN_TOLERANCE = 1e-6
CHECKS = {"MILP_objective_replay", "noninteger_MILP", "path_carbon", "tie_objective_replay",
          "tie_own_bound", "tie_first_action_link", "fixed_first_action", "plan_carbon",
          "dispatch_must_be_nonnegative_integers", "shared_route_capacity", "cumulative_carbon_budget",
          "arrival_after_episode"}
TRACE = None


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def guarded_path(directory, name):
    target = (directory / name).resolve()
    if directory.resolve() != OUT.resolve() or target.parent != OUT.resolve():
        raise ValueError("evidence output outside audit directory")
    return target


def check(ok, label):
    if not ok:
        raise RuntimeError(label)


def finite(value):
    return float(value) if value is not None and math.isfinite(value) else None


def normalize(value):
    """JSON with explicit keys for tuple-indexed solution dictionaries."""
    if isinstance(value, dict):
        return sorted([[normalize(k), normalize(v)] for k, v in value.items()], key=lambda pair: str(pair[0]))
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, (tuple, list)):
        return [normalize(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


def fingerprint(value):
    data = json.dumps(normalize(value), separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(data).hexdigest()


def checked_call(fn):
    try:
        return fn(), None
    except ValueError as exc:
        msg = str(exc)
        if msg in CHECKS or msg.startswith(("MILP_not_optimal:", "ACCOUNTING FAILURE ")):
            return None, msg
        raise


def side(status, value, bound, action, replay, **extra):
    return dict(status=status, objective=finite(value), dual_bound=finite(bound), action=action,
                replayed_objective=finite(replay), **extra)


def epsilon(layer, value):
    return (1e-7 if layer == "R1" else 0.01) + 1e-6 * abs(value or 0)


def classify(row):
    """Derive a single mutually exclusive class from the two recorded sides."""
    if row.get("incomparable"):
        return "incomparable"
    a, b = row["on"], row["off"]
    tol = epsilon(row["layer"], a["objective"] if a["objective"] is not None else b["objective"])
    for label, x, y in (("on", a, b), ("off", b, a)):
        if x["status"] == "infeasible" and y["replayed_objective"] is not None:
            return f"false_infeasible_{label}"
    if any(x.get("error") and not x["error"].startswith("MILP_not_optimal:") for x in (a, b)):
        return "replay_failure"
    if a["status"] == b["status"] == "infeasible":
        return "agree"
    limited = any(x["status"] == "limited" for x in (a, b))
    interval = row.get("interval", False) or (
        row["layer"] == "F1" and any((x["mip_gap"] or 0) > 1e-9 for x in (a, b))
    )
    for label, x, y in (("on", a, b), ("off", b, a)):
        bound = x["dual_bound"] if interval or x["status"] != "optimal" else x["objective"]
        if bound is not None and y["objective"] is not None and bound > y["objective"] + tol:
            if not interval and x["status"] == "optimal" and y["replayed_objective"] is not None:
                return f"false_optimum_{label}"
            return "bound_contradiction"
    if limited:
        if row["layer"] == "R1" and not any(
            x["dual_bound"] is not None and y["objective"] is not None for x, y in ((a, b), (b, a))
        ):
            return "uncheckable"
        return "time_limited"
    if a["status"] != "optimal" or b["status"] != "optimal":
        return "undetermined"
    if interval and abs(a["objective"] - b["objective"]) > tol:
        return "interval_agreement" if all(x["dual_bound"] is not None for x in (a, b)) else "undetermined"
    if abs(a["objective"] - b["objective"]) > tol:
        return "undetermined"
    if row["layer"] == "network" and "component_max_abs_diff" in row:
        return "agree" if max(row["component_max_abs_diff"].values()) <= PLAN_TOLERANCE else "tie"
    return "tie" if a["action"] != b["action"] else "agree"


def reproduction(original, fresh, purpose):
    keys = ("objective",) if purpose in ("B1", "LB") else ("status", "objective", "dual_bound", "action")
    return all(original[k] == fresh[k] for k in keys)


class Capture:
    def __init__(self, mode, object_id=None):
        self.mode = mode
        self.object_id = object_id
        self.calls = []
        self.arrays = None
        self.result = None
        self.model = None

    def record(self, **fields):
        self.calls.append(fields)
        if TRACE is not None:
            TRACE(dict(id=self.object_id, side=self.mode, **fields))

    @contextmanager
    def scipy(self):
        from scipy.optimize import milp

        from rolling_inventory import planning as inventory
        from rolling_tree import planning as tree

        def invoke(c, *, integrality, bounds, constraints, options):
            options = {**options, "presolve": self.mode == "on"}
            self.arrays = (c, integrality, bounds, constraints)
            start = time.monotonic()
            res = milp(c, integrality=integrality, bounds=bounds, constraints=constraints, options=options)
            self.result = res
            self.record(pid=os.getpid(), options=options, status=int(res.status), seconds=time.monotonic()-start)
            return res

        with patch.object(tree, "milp", invoke), patch.object(inventory, "milp", invoke):
            yield

    @contextmanager
    def pulp(self, *, network=False, expected_class=None):
        import highspy
        import pulp

        original = pulp.LpProblem.solve
        original_highs = pulp.HiGHS
        expected = "choose" if self.mode == "on" else "off"

        def run(problem, solver=None, **kwargs):
            if expected_class is not None:
                check(type(solver) is expected_class, "unexpected solver path in archived A")
            start = time.monotonic()
            result = original(problem, solver, **kwargs)
            model = problem.solverModel
            code, option = model.getOptionValue("presolve")
            self.record(pid=os.getpid(), presolve=option, status=str(model.getModelStatus()),
                        seconds=time.monotonic()-start)
            check(code == highspy.HighsStatus.kOk and option == expected, f"unexpected HiGHS presolve: {option}")
            if self.model is None:
                self.model = model
            return result

        def factory(*args, **kwargs):
            if self.mode == "off":
                kwargs["presolve"] = "off"
            return original_highs(*args, **kwargs)

        with ExitStack() as stack:
            stack.enter_context(patch.object(pulp.LpProblem, "solve", run))
            if network:
                stack.enter_context(patch.object(pulp, "HiGHS", factory))
            yield

    def direct(self):
        """One paired adjudication round on the very arrays passed to the primary backend."""
        import highspy

        if self.arrays is not None:
            c, integrality, bounds, constraints = self.arrays
            matrix = constraints.A.tocsr()
            lp = highspy.HighsLp()
            lp.num_col_, lp.num_row_ = matrix.shape[1], matrix.shape[0]
            lp.col_cost_, lp.col_lower_, lp.col_upper_ = c, bounds.lb, bounds.ub
            lp.row_lower_, lp.row_upper_ = constraints.lb, constraints.ub
            lp.integrality_ = [highspy.HighsVarType(int(v)) for v in integrality]
            lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
            lp.a_matrix_.start_, lp.a_matrix_.index_, lp.a_matrix_.value_ = matrix.indptr, matrix.indices, matrix.data
        else:
            lp = self.model.getLp()
        results = []
        for option in ("on", "off"):
            h = highspy.Highs()
            for k, v in (("output_flag", False), ("presolve", option), ("time_limit", 120.0), ("mip_rel_gap", 0.0)):
                check(h.setOptionValue(k, v) == highspy.HighsStatus.kOk, k)
            check(h.passModel(lp) == highspy.HighsStatus.kOk, "direct model load")
            h.run()
            code, actual = h.getOptionValue("presolve")
            check(code == highspy.HighsStatus.kOk and actual == option, "direct presolve")
            info = h.getInfo()
            results.append(dict(presolve=actual, status=str(h.getModelStatus()), pid=os.getpid(),
                                objective=finite(h.getObjectiveValue()) if h.getSolution().value_valid else None,
                                dual_bound=finite(info.mip_dual_bound)))
            if TRACE is not None:
                TRACE(dict(id=self.object_id, side="direct_" + option, **results[-1]))
        return results


def decide(row, capture):
    label = classify(row)
    if (label in ("undetermined", "bound_contradiction", "replay_failure") and not row.get("incomparable")
            and all(row[k]["status"] != "limited" for k in ("on", "off"))):
        row["direct"] = capture.direct()
    return row
