"""Static network objects, common derived inputs and claim intervals."""
import numpy as np

from presolve_audit.core import ROOT, Capture, check, checked_call, decide, fingerprint, read, side

SOURCE = ROOT / "benchmark_results/network_planning/results.json"


def vector_differences(on, off):
    """Compare every coordinate of Plan.solution, including sparse implicit zeros."""
    check(on.keys() == off.keys(), "network solution components")
    differences = {}
    for key, a in on.items():
        b = off[key]
        if isinstance(a, dict):
            delta = max((abs(a.get(i, 0) - b.get(i, 0)) for i in a.keys() | b.keys()), default=0.0)
        else:
            check(a.shape == b.shape, "network solution shape: " + key)
            delta = np.max(np.abs(a - b), initial=0.0)
        differences[key] = float(delta)
    return differences


def objects(name, net):
    cases = ["impact/normal", "impact/red_sea"] if name == "asml" else []
    return [*cases, "frontier/base", "frontier/75", "RP", *["WS/" + sc.name for sc in net.scenarios()], "EEV"]


def run(name, gap, derived, cases=None, *, emit, vectors_only=False):
    from network_planning.analysis import plan_row
    from network_planning.data import build_network
    from network_planning.model import solve

    net = build_network(name, 12, 16, 7)
    saved = read(SOURCE)["networks"][name]
    base = gap == 0.001
    for case in objects(name, net) if cases is None else cases:
        solutions = {}
        result = dict(id=name + "/" + case, layer="network", gap=gap, interval=base)
        opts = dict(mip_gap=gap, time_limit=600 if not base else 60)
        scenarios = [net.scenario("normal", 1.0)]
        archived = None
        if case.startswith("impact/"):
            tag = case.split("/")[1]
            scenarios = [net.scenario(tag, 1.0)]
            archived = next(x for x in saved["scenario_impact"] if x["scenario"] == tag)
        elif case.startswith("frontier/"):
            opts.update(service_level=0.98, terminal_hard=True)
            if case == "frontier/75":
                opts.update(carbon_cap_kg=0.75 * derived["e0"] * 1000, duals=True)
            level = 1.0 if case == "frontier/base" else 0.75
            archived = next(x for x in saved["frontier"]["points"] if x["level"] == level)
        else:
            scenarios = net.scenarios()
            opts.update(time_limit=120 if base else 600)
            if case.startswith("WS/"):
                tag = case.split("/")[1]
                scenarios = [next(s for s in scenarios if s.name == tag).with_probability(1.0)]
            else:
                opts.update(reveal_week=3)
                if case == "EEV":
                    opts.update(fixed_first_stage=derived["nominal"])
        for mode in ("on", "off"):
            capture = Capture(mode, f"{result['id']}/{gap}")
            with capture.pulp(network=True):
                plan, error = checked_call(lambda sc=scenarios, kw=opts: solve(net, sc, **kw))
            if error is not None:
                result[mode] = side("unknown", None, None, None, None, calls=capture.calls, error=error)
                continue
            check(len(capture.calls) == (2 if opts.get("duals") and plan.feasible else 1), "network call count")
            status = {"optimal": "optimal", "feasible": "limited", "not_solved": "limited",
                      "infeasible": "infeasible"}.get(plan.status, "unknown")
            result[mode] = side(status, plan.objective, plan.stats["dual_bound"],
                                fingerprint(plan.solution) if plan.feasible else None,
                                plan.metrics["total_cost_usd"] if plan.feasible and not plan.issues else None,
                                raw_status=plan.status, mip_gap=plan.stats["mip_gap"], calls=capture.calls,
                                issues=plan.issues, error="network accounting issues" if plan.issues else None)
            if plan.feasible:
                solutions[mode] = plan.solution
                result[mode]["kpis"] = plan_row(plan)
                if case == "frontier/base":
                    e0 = plan.metrics["emissions_t"]
                    if base and mode == "on":
                        check(round(e0, 4) == saved["frontier"]["baseline_emissions_t"], "network emission archive")
                        derived["e0"] = e0
                    result[mode]["alternative_e0"] = e0
                if case == "WS/normal":
                    first = plan.first_stage(3)
                    if base and mode == "on":
                        derived["nominal"] = first
                    result[mode]["nominal_sha256"] = fingerprint(first)
                if case == "EEV":
                    result[mode]["fixed_first_stage_sha256"] = fingerprint(derived["nominal"])
                if case == "frontier/75":
                    result[mode]["cap_kg"] = opts["carbon_cap_kg"]
            if mode == "on" and base:
                if archived is not None:
                    values = result[mode].get("kpis", {"status": plan.status})
                    checks = {k: (v == archived[k]) for k, v in values.items() if k != "solve_seconds"}
                elif case in ("RP", "EEV"):
                    checks = {"objective": plan.feasible and round(plan.objective_usd, 2) == saved["stochastic"][case]}
                else:
                    ref = saved["stochastic"]["per_scenario"][tag]["perfect_information_usd"]
                    checks = {"objective": plan.feasible and round(plan.objective_usd, 2) == ref}
                result["archive_checks"] = checks
                if not all(checks.values()):
                    emit(dict(result, incomparable="original-gap on failed archived metric reproduction"))
                    raise RuntimeError(f"network archived metrics failed: {name}/{case}/{checks}")
            if not base and (plan.stats["mip_gap"] is None or plan.stats["mip_gap"] > gap):
                result["interval"] = True
        if solutions.keys() == {"on", "off"}:
            result["component_max_abs_diff"] = vector_differences(solutions["on"], solutions["off"])
        if vectors_only:
            check("component_max_abs_diff" in result, "missing feasible network plan")
            emit(result)
        else:
            emit(decide(result, capture))
    return derived


def claims(rows):
    results = []
    for gap in (0.001, 0.000001):
        for name in ("asml", "marvell"):
            points = {r["id"][len(name)+1:]: r for r in rows if r["id"].startswith(name+"/") and r["gap"] == gap}
            pairs = [("25% carbon reduction", "frontier/75", "frontier/base"), ("VSS", "EEV", "RP")]
            if name == "asml":
                pairs.append(("Red Sea", "impact/red_sea", "impact/normal"))
            for metric, numer, denom in pairs:
                if numer not in points or denom not in points:
                    continue
                out = dict(network=name, gap=gap, metric=metric)
                for mode in ("on", "off"):
                    if mode not in points[numer] or mode not in points[denom]:
                        break
                    a, b = points[numer][mode], points[denom][mode]
                    ub, lb, ref, low = a["objective"], a["dual_bound"], b["objective"], b["dual_bound"]
                    if None in (ub, lb, ref, low):
                        break
                    lb, low = min(lb, ub), min(low, ref)
                    if metric == "VSS":
                        value, interval = ub-ref, [lb-ref, ub-low]
                    else:
                        value, interval = 100*(ub/ref-1), [100*(lb/ref-1), 100*(ub/low-1)]
                    out[mode] = dict(point=value, interval=interval)
                if "off" in out:
                    if points[numer]["interval"] or points[denom]["interval"]:
                        on, off = out["on"]["interval"], out["off"]["interval"]
                        out["overlap"] = max(on[0], off[0]) <= min(on[1], off[1])
                    out["delta"] = out["off"]["point"]-out["on"]["point"]
                    results.append(out)
    return results
