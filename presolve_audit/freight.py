"""Freight comparisons at frozen schedules, starts and first-stage designs."""
import hashlib
import subprocess
import sys
import types
from dataclasses import replace

from presolve_audit.core import ROOT, Capture, check, checked_call, decide, epsilon, fingerprint, read, side

REVISION = "b2ceb2b"
SOURCE_HASH = "2e2591ba27086d6b288e14fe677e34812b5131076f82add47de9f6c968906489"
RESULTS = ROOT / "benchmark_results/electric_freight_v2"


def archived_module(mode):
    source = subprocess.check_output(["git", "show", f"{REVISION}:electric_freight/fleet.py"], cwd=ROOT)
    check(hashlib.sha256(source).hexdigest() == SOURCE_HASH, "archived fleet source SHA256")
    module = types.ModuleType("electric_freight.archived_presolve_" + mode)
    module.__file__ = str(ROOT / "electric_freight/fleet.py")
    sys.modules[module.__name__] = module
    exec(compile(source, f"{REVISION}:electric_freight/fleet.py", "exec"), module.__dict__)
    if mode == "off":
        class Disabled(module.StartedHiGHS):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, presolve="off", **kwargs)
        module.StartedHiGHS = Disabled
    return module


def perform(cfg, sc, fuel, mode, fn, *, object_id=None, expected_class=None):
    from scripts.run_fleet import compact

    capture = Capture(mode, object_id)
    with capture.pulp(expected_class=expected_class):
        raw, solver_error = checked_call(fn)
    if solver_error:
        return None, None, side("unknown", None, None, None, None, calls=capture.calls, error=solver_error), capture
    check(bool(capture.calls), "missing freight solve")
    compacted, error = checked_call(lambda: compact(cfg, sc, raw, fuel))
    status = {"optimal": "optimal", "feasible": "limited", "not_solved": "limited",
              "infeasible": "infeasible"}.get(raw["status"], "unknown")
    cost = None if compacted is None else compacted.get("accounting", {}).get("total_cost_usd")
    # Compact stores rounded cost; audit_plan checks it against the full-precision incumbent.
    result = side(status, raw.get("objective_usd"), raw["stats"]["dual_bound"],
                  fingerprint([raw["first_stage"], raw["solution"]]) if "solution" in raw else None,
                  raw.get("objective_usd") if cost is not None else None, raw_status=raw["status"],
                  mip_gap=raw["stats"]["mip_gap"], accounting_cost=cost, calls=capture.calls, error=error)
    return raw, compacted, result, capture


def differences(now, saved, fields):
    if now is None:
        return ["accounting"]
    bad = [k for k in fields if k not in now or k not in saved or now[k] != saved[k]]
    if now.get("objective_usd") is None or abs(now["objective_usd"] - saved["objective_usd"]) > 1e-5:
        bad.append("objective_usd")
    return bad


FIELDS = ("first_stage", "week_types", "trips", "accounting")


def diesel(item, emit):
    from electric_freight.fleet import load_v2
    from scripts.run_fleet import protocol, scenario_for

    spec, cfg = protocol(), load_v2()
    sc = scenario_for(cfg, spec["scenarios"][item["scenario"]], item["instance"])
    check(item["code_version"] == REVISION, "archived A revision")
    row = dict(id=item["id"], layer="F1", group="C3", archive_sha256=SOURCE_HASH,
               interval=item["stats"]["mip_gap"] > 1e-9)
    for mode in ("on", "off"):
        module = archived_module(mode)
        def call(mod=module):
            return mod.solve(cfg, [sc], mode="diesel", **spec["solver"])
        _, compacted, row[mode], capture = perform(cfg, sc, "diesel", mode, call, object_id=row["id"],
                                                   expected_class=module.StartedHiGHS)
        if mode == "on":
            row["archive_differences"] = differences(compacted, item, FIELDS)
            if row["archive_differences"]:
                emit(dict(row, incomparable="archived A reproduction failed"))
                return
    emit(decide(row, capture))


def fixed(item, emit):
    from electric_freight import fleet, stochastic
    from scripts.run_fleet import protocol

    spec, cfg = protocol(), fleet.load_v2()
    cfg_sc = spec["stochastic"]
    scenarios = stochastic.scenario_set(cfg, cfg_sc["scenarios"], cfg_sc["instance"])
    sc = replace(next(s for s in scenarios if s.name == item["scenario"]), probability=1.0)
    design = item["first_stage"]
    row = dict(id="fixed/" + item["phase"] + "/" + sc.name, layer="F1", group="C2",
               design=stochastic.key(design), scenario=sc.name, fixed_first_stage_sha256=fingerprint(design),
               start=None, original=item["objective_usd"])
    for mode in ("on", "off"):
        opts = {} if mode == "on" else {"highs_options": {"presolve": "off"}}

        def call(options=opts):
            return fleet.solve(cfg, [sc], fixed_first_stage=design, start=None, **options, **spec["solver"])

        _, _, row[mode], capture = perform(cfg, sc, "joint", mode, call, object_id=row["id"])
    emit(decide(row, capture))


def sensitivity(emit):
    from electric_freight import fleet
    from scripts.run_fleet import protocol, saved, scenario_for, sensitivity_jobs

    spec, archive = protocol(), saved()
    job = next(j for j in sensitivity_jobs(spec) if j["meta"]["case"] == "capex_0.5" and j["plans"] == "BC")
    cfg = fleet.load_v2(job["config_overrides"])
    sc = scenario_for(cfg, job["scenario"], job["instance"])
    originals = {k: archive[job["id"]+"/"+k] for k in ("A", "B", "B*", "C")}
    on = {}

    def solve(label, opts):
        shared = {**spec["solver"], **opts}
        if label == "A":
            return fleet.solve(cfg, [sc], mode="diesel", **shared)
        if label == "step1":
            return fleet.solve(cfg, [sc], mode="relaxed", **shared)
        if label == "B":
            if opts:
                # The on-side replay establishes which cargo fixing was actually used.
                schedule = on["step1"]
                if on["B"]["cargo_fixing"] == "week_types":
                    schedule = dict(schedule, cargo_fixing="week_types")
                return fleet.solve(cfg, [sc], mode="joint", fixed_schedule=schedule, **shared)
            return fleet.sequential(cfg, [sc], step1=on["step1"], **shared)
        if label == "B*":
            return fleet.sequential(cfg, [sc], best_tie_break=True, step1=on["step1"],
                                    start=on["B"]["values"], **shared)
        start = min((on["B"], on["B*"]), key=lambda plan: plan["objective_usd"])
        return fleet.solve(cfg, [sc], start=start["values"], **shared)

    blocked = None
    for label in ("A", "step1", "B", "B*", "C"):
        row = dict(id=job["id"]+"/"+label, layer="F1", group="C1")
        if blocked:
            emit(dict(row, incomparable=blocked))
            continue
        fuel = {"A": "diesel", "step1": "relaxed"}.get(label, "joint")
        for mode in ("on", "off"):
            options = {} if mode == "on" else {"highs_options": {"presolve": "off"}}
            raw, compacted, row[mode], capture = perform(
                cfg, sc, fuel, mode, lambda tag=label, opts=options: solve(tag, opts), object_id=row["id"])
            if mode == "on":
                if label == "step1":
                    original = dict(originals["B"]["step_1"], accounting=originals["B"]["step_1_accounting"])
                    diff = differences(compacted, original, ("status", "accounting"))
                else:
                    diff = differences(compacted, originals[label], FIELDS)
                row["archive_differences"] = diff
                if diff:
                    reason = f"archived {label} reproduction failed"
                    emit(dict(row, incomparable=reason))
                    if label != "A":
                        blocked = reason
                    break
                on[label] = raw
        else:
            if label == "C":
                row["diesel_archived"] = originals["A"]["objective_usd"]
                row["on_C_bound_archived"] = originals["C"]["stats"]["dual_bound"]
            emit(decide(row, capture))


def scope():
    from scripts.run_fleet import saved

    stochastic = read(RESULTS / "stochastic.json")
    rows = [r for r in stochastic["solves"] if r["phase"] in ("normal design", "other designs")
            and r["status"] == "optimal" and r["stats"]["mip_gap"] <= 0.001]
    cases = {(r["phase"], r["scenario"]) for r in rows}
    expected = {(p, s) for p in ("normal design", "other designs") for s in ("border_congestion", "demand_surge")}
    check(cases == expected | {("other designs", "normal")} and len(rows) == 5, "fixed design scope")
    archived = [r for r in saved().values() if r["group"] == "deterministic" and r["plan"] == "A"]
    check(len(archived) == 12, "diesel scope")
    return rows, archived


def yard(rows):
    data = read(RESULTS / "stochastic.json")
    design = next(x for x in data["candidates"] if x["origin"] == ["sg_window"])
    fixed_rows = {r["scenario"]: r for r in rows if r.get("design") == design["key"]}
    if len(fixed_rows) != 3:
        return None
    summary = {"retained_archive": ["tight_space", "grid_cut", "sg_window"], "original_interval": design["interval"]}
    for mode in ("on", "off"):
        low, total = 0.0, 0.0
        for scenario, p in data["scenarios"].items():
            if scenario in fixed_rows:
                obj = fixed_rows[scenario][mode]["objective"]
                bound = fixed_rows[scenario][mode]["dual_bound"]
            else:
                saved = data["table"][design["key"]][scenario]
                obj, bound = saved["objective_usd"], saved["dual_bound"]
            if obj is None or bound is None:
                return None
            total += p * obj
            low += p * min(obj, bound)
        summary[mode] = [low, total]
    sources = []
    for row in fixed_rows.values():
        bound = row["off"]["dual_bound"]
        feasible = row["on"]["replayed_objective"]
        if feasible is not None and bound > feasible + epsilon("F1", row["on"]["objective"]):
            sources.append(row["id"])
    summary["contains_contradictory_bound"] = bool(sources)
    summary["off_contradictory_bound_ids"] = sorted(sources)
    if sources:
        summary["off"][0] = None
    return summary
