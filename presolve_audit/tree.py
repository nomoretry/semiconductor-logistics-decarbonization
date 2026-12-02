"""Reconstruct individual rolling-study calls from frozen observations."""
import json
from collections import Counter

import numpy as np

from presolve_audit.core import ROOT, Capture, check, checked_call, finite, read, side
from rolling_inventory import planning as inventory
from rolling_inventory.environment import Environment, carbon, validate
from rolling_tree import closing, experiment_v2, planning, stability
from rolling_tree.experiment import array_digest

RESULTS = ROOT / "benchmark_results"
ORDER = ("A1 fixed", "A1 free", "M2*:tie", "M1", "M2:own", "M2*:own", "B1", "LB")


def lines(path):
    with path.open(encoding="utf-8") as file:
        for line in file:
            yield json.loads(line)


def archived(record, action, purpose):
    status = {0: "optimal", 1: "limited", 2: "infeasible"}.get(record["status"], "unknown")
    replay = record.get("replayed_objective")
    if purpose in ("B1", "LB"):
        replay = record.get("objective")
    return side(status, record.get("objective"), record.get("dual_bound"), action, replay,
                raw_status=record["status"], seconds=record["wall_seconds"], source="archive",
                mip_gap=finite(record.get("mip_gap")))


def catalogue():
    _, states = stability._inputs(experiment_v2.PILOT)
    jobs = []
    for study, phase in (("rolling_tree_materiality", "formal"), ("rolling_tree_materiality", "trial"),
                         ("rolling_tree_consensus", "formal")):
        folder = RESULTS / study
        cfg = read(folder / "config.json")["single_tree_config"]
        for index, row in enumerate(lines(folder / (phase + ".jsonl"))):
            for i, call in enumerate(row["calls"]):
                fixed = call["fixed_action"]
                purpose = "A1 free" if fixed is None else "A1 fixed"
                jobs.append(dict(id=f"{study}/{phase}/{index}/{i}", purpose=purpose, study=study, key=row["key"],
                                 obs=states[tuple(row["key"])][1], cfg=cfg, seed=call["seed"], tier=call["tier"],
                                 fixed=fixed, tree=call["tree"], original=archived(call["solver"],
                                 call["solution"]["action"] if call["solution"] else None, purpose)))
    cfg = read(closing.OUTPUT / "config.json")
    tasks = closing.ordered_tasks(cfg)
    check(closing.path_index(tasks, cfg) == read(closing.OUTPUT / "tasks.json"), "closing task SHA256")
    tasks = {task["id"]: task for task in tasks}
    traces = {(tr["id"], tr["method"]): tr for tr in lines(closing.OUTPUT / "traces.jsonl")}
    logs = list(lines(closing.OUTPUT / "solves.jsonl"))
    own = {}
    ties = {}
    for rec in logs:
        purpose = rec["purpose"]
        if purpose in ("M2*:own", "M2*:tie"):
            key = rec["path"], rec["t"], rec["sampler_seed"]
            group = own if purpose == "M2*:own" else ties
            check(key not in group, "duplicate closing key")
            group[key] = rec
    check(own.keys() == ties.keys() and len(ties) == 1760, "closing tie key coverage")
    for rec in logs:
        purpose, path, t = rec["purpose"], rec["path"], rec["t"]
        item = dict(id=f"closing/{rec['solve']}", purpose=purpose, study="closing", key=[path, t],
                    original=archived(rec, rec.get("first_action"), purpose))
        if purpose == "LB":
            task = tasks[path]
            item.update(obs=Environment(task).observe(), demand=task["demand"])
        else:
            row = traces[path, rec["trajectory"]]["rows"][t]
            item.update(obs=row["observation"], info=row["planning"], cfg=cfg, seed=rec["sampler_seed"])
            if purpose == "M2*:tie":
                value = own[path, t, rec["sampler_seed"]]["replayed_objective"]
                check(rec["own_bound"] == value + (1e-7 + 1e-6 * abs(value)), "tie bound")
                item["own_value"] = value
        jobs.append(item)
    counts = Counter(j["purpose"] for j in jobs)
    check([counts[x] for x in ORDER] == [659, 714, 1760, 1760, 1760, 1760, 1920, 160], "R1 scope")
    return sorted(jobs, key=lambda j: ORDER.index(j["purpose"]))


def reconstruct(job):
    purpose, obs = job["purpose"], job["obs"]
    if purpose.startswith("A1 "):
        model, paths, variance = stability._model(obs, job["cfg"], job["seed"], job["tier"])
        check(stability._tree_summary(model, paths, variance) == job["tree"], "A1 tree digest")
        return model, None
    if purpose == "LB":
        return np.asarray([job["demand"]]), None
    info = job["info"]
    if purpose == "B1":
        paths = experiment_v2.anchor_paths(obs)
        check(array_digest(paths) == info["scenarios_sha256"], "B1 paths SHA256")
        return paths, None
    cfg = job["cfg"]
    planner = experiment_v2.PlannerV2(cfg["v2"], cfg["fit"]["fitted_variance"], None,
                                      cfg["selection"]["shape"], cfg["selection"]["prior_strength"], job["seed"])
    variance = planner.variance(obs)
    check(variance == info["common_variance"], "closing common variance")
    paths, labels, depth = planner.joint(obs, variance)
    check(array_digest(paths) == info["joint_sha256"], "joint tree SHA256")
    if purpose == "M1":
        return planning.Model(obs, paths, depth), None
    mixed = planner.shuffled(obs, paths, labels, depth)
    check(array_digest(mixed) == info["shuffled_sha256"], "shuffled tree SHA256")
    own = planning.Model(obs, mixed, depth)
    return (planning.Model(obs, paths, depth), own) if purpose == "M2*:tie" else (own, None)


def solve_side(job, mode, built):
    model, own = built
    capture = Capture(mode, job["id"])
    purpose = job["purpose"]
    anchor = purpose in ("B1", "LB")
    obs = job["obs"]

    def solve():
        if anchor:
            return inventory.solve(obs, model, paced=purpose != "LB")
        if own is not None:
            return planning.tie_robust(model, own, job["own_value"], job["cfg"]["v2"]["tie_tolerance"], 30)
        if purpose == "A1 fixed":
            return planning.solve_fixed_first(model, job["fixed"], 30)
        return planning.solve(model, 30)

    with capture.scipy():
        result, error = checked_call(solve)
    raw = capture.result
    if raw is None:
        check(result is not None and result[1]["message"] == "action_outside_model_bounds", "missing SciPy call")
        return side("infeasible", None, None, None, None, calls=[], raw_status=None), capture
    status = {0: "optimal", 1: "limited", 2: "infeasible"}.get(raw.status, "unknown")
    value, replay, action = finite(raw.fun), None, None
    if result is not None:
        solution, record = result
        if anchor:
            replay = value = record["objective"]
            action = None if purpose == "LB" else solution[0]
        elif solution is not None:
            replay, action = solution["value"], solution["action"]
    if raw.status == 1 and raw.x is not None:
        # Original wrappers discard limited incumbents. Check it before drawing a conclusion.
        def replay_incumbent():
            if anchor:
                _, h, n = model.shape
                r = len(obs["public"]["lead"])
                vec = raw.x[:h*n*r]
                if np.max(np.abs(vec - np.rint(vec))) > 1e-5:
                    raise ValueError("noninteger_MILP")
                schedule = np.rint(vec).astype(int).reshape(h, n, r)
                for u, act in enumerate(schedule):
                    validate(act, dict(obs, t=obs["t"]+u))
                budget = capture.arrays[3].ub[-1]
                if sum(carbon(a, obs["public"]) for a in schedule) > budget + 1e-6:
                    raise ValueError("plan_carbon")
                return float(np.mean([inventory.path_cost(obs, schedule, d) for d in model]))
            val = model.replay(raw.x[:model.size])
            if own is not None:
                x = raw.x[model.size:]
                if own.replay(x) > capture.arrays[3].ub[-1] + 1e-6:
                    raise ValueError("tie_own_bound")
                if own.first_action(x) != model.first_action(raw.x):
                    raise ValueError("tie_first_action_link")
            return val
        replay, issue = checked_call(replay_incumbent)
        if issue:
            error = issue
        if replay is not None and abs(raw.fun-replay) > 1e-5 + 1e-8 * abs(replay):
            error, replay = "MILP_objective_replay", None
    return side(status, value, getattr(raw, "mip_dual_bound", None), action, replay, raw_status=int(raw.status),
                mip_gap=finite(getattr(raw, "mip_gap", None)), error=error, calls=capture.calls), capture
