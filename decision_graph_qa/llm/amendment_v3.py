"""Offline allocation decompositions, residual clues and diagnostic readings for the v3 pilot."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Iterator
from math import floor, fsum
from pathlib import Path
from typing import Any, cast

from ..ablation import split_by_sku
from ..consequence import Consequences
from ..eval_statistics import bootstrap_clusters
from ..planner import Model, Record, scenarios, tolerance, window
from ..scoring import answer_map, grade_graph
from . import misread_v3
from .ablation_optima import LIMIT, Action, combine, optimum, ties
from .data import LlmError, canonical, digest, load_config, plan, read_jsonl, verified_manifest, verify_file
from .reader_v3 import parse
from .score import _replay
from .statement import prompt_file, write_gzip
from .statement_check import load_graphs

PLANS = ("P_full", "P_pool", "P_split", "P_lr", "P_rr")
METRICS = ("cost", "fill_rate_pp", "emissions")
FILES = ("i5_decomposition.jsonl.gz", "i1_clues.jsonl.gz", "misread_I5.jsonl.gz")
PILOT_CLUES = {"test-stable-5171/mpc_scenarios/0", "test-downshift-5179/base_stock/0",
               "test-stable-5227/mpc_scenarios/3"}


def require(ok: bool, message: str) -> None:
    if not ok:
        raise LlmError(message)


def clues(obs: Record) -> Record:
    """Infer aggregate bounds from visible fields; use the actual pipeline only to check them."""
    p, t = obs["public"], obs["t"]
    require(p["lead"] == [2, 1], "I1 bounds require slow/fast leads of 2/1")
    initial = t == 0 and any(any(row) for row in p["initial_pipeline"][:window(obs)])
    result: Record = {"initial": initial, "exact_positive": False, "partial_positive": False, "clue": initial,
                      "used": None, "arrived_kg": None, "lo": None, "hi": None, "true_next_kg": None}
    if t == 0:
        return result
    mass = p["mass"]
    used = p["carbon_budget"] - obs["carbon_remaining"]
    arrived = sum(m * (obs["stock"][i] - obs["backlog"][i] - p["initial_inventory"][i]
                       + sum(row[i] for row in obs["history"]) - sum(row[i] for row in p["initial_pipeline"][:t+1]))
                  for i, m in enumerate(mass))
    slow, fast = p["emissions"]
    slow_cap, fast_cap = p["capacity"]
    highest_fast = min(arrived, fast_cap * t)
    inferred = (used - fast * highest_fast) / slow + highest_fast - arrived
    lo, hi = max(0, inferred), min(slow_cap, used / slow - arrived)
    if t == 1:
        require(highest_fast == arrived, "First-period arrivals exceed fast capacity")
        hi = min(hi, inferred)
    require(abs(lo-round(lo)) <= 1e-9 and abs(hi-round(hi)) <= 1e-9, "Noninteger carbon-accounting bounds")
    lo, hi = round(lo), round(hi)
    true = sum(m * q for m, q in zip(mass, obs["pipeline"][t+1], strict=True))
    require(lo <= true <= hi, f"I1 bounds [{lo}, {hi}] exclude {true} kg")
    result.update(used=used, arrived_kg=arrived, lo=lo, hi=hi, true_next_kg=true, exact_positive=0 < lo == hi,
                  partial_positive=0 < lo < hi, clue=0 < lo == hi)
    return result


def whole_units(capacity: int, shares: list[float], masses: list[int], variant: str) -> list[int]:
    raw = [capacity * share for share in shares]
    units = [floor(x / m) for x, m in zip(raw, masses, strict=True)]
    left = capacity - sum(q*m for q, m in zip(units, masses, strict=True))
    order = sorted(range(len(masses)), key=lambda i: raw[i] - units[i]*masses[i], reverse=True)
    while left:
        previous = left
        for i in order:
            if masses[i] <= left:
                units[i] += 1
                left -= masses[i]
                if variant == "P_lr":
                    break
        if left == previous:
            break
    return [q*m for q, m in zip(units, masses, strict=True)]


def variants(obs: Record) -> dict[str, list[Model]]:
    draws = scenarios(obs)
    p = obs["public"]
    parts = split_by_sku(obs)
    caps = [part["public"]["capacity"] for part in parts]
    pooled = [sum(route) for route in zip(*caps, strict=True)]
    result = {"P_full": [Model(obs, draws)], "P_pool": [Model(dict(obs, public=dict(p, capacity=pooled)), draws)],
              "P_split": [Model(part, draws[:, :, i:i+1]) for i, part in enumerate(parts)]}
    weights = [x*m for x, m in zip(p["base_mean"], p["mass"], strict=True)]
    shares = [w/sum(weights) for w in weights]
    for name in ("P_lr", "P_rr"):
        limits = [whole_units(cap, shares, p["mass"], name) for cap in p["capacity"]]
        result[name] = [Model(dict(part, public=dict(part["public"], capacity=[line[i] for line in limits])),
                              draws[:, :, i:i+1]) for i, part in enumerate(parts)]
    return result


def outcome(compare: Consequences, action: Action) -> Record:
    record = compare.compare(action)
    require(record["status"] == "ok", "Allocator action violates true constraints")
    delta = record["delta"]
    return {"cost": delta["cost"], "fill_rate_pp": 100 * delta["fill_rate"], "emissions": delta["emissions"]}


def decomposition(graph: Record, frozen: Record, compare: Consequences) -> Record:
    gold = answer_map(graph)["B"]
    result: dict[str, Record] = {}
    for name, models in variants(graph["observation"]).items():
        plans = [optimum(m) for m in models]
        value = sum(m.value(ref) for m, ref in zip(models, plans, strict=True))
        vertex = combine(plans)[0]
        action = gold if name == "P_full" else vertex
        if name == "P_full":
            require(abs(value - graph["objective"]) <= tolerance(graph["objective"]), "P_full objective mismatch")
        if name == "P_split":
            require(abs(value - frozen["objective"]) <= tolerance(frozen["objective"]) and action == frozen["planner"],
                    "P_split differs from frozen I5")
        if name in ("P_pool", "P_lr", "P_rr"):
            optimal = ties(models, plans)
        else:
            optimal = [action] if name == "P_full" else frozen["ties"]
        effects = [outcome(compare, a) for a in optimal]
        result[name] = {"objective": value, "action": action, "returned_vertex": vertex,
                        "delta": outcome(compare, action),
                        "evaluated_actions": optimal, "truncated": len(optimal) == LIMIT, "tie_deltas": effects,
                        "range": {k: [min(d[k] for d in effects), max(d[k] for d in effects)] for k in METRICS}}
    full = result["P_full"]["objective"]
    split = result["P_split"]["objective"]
    for name in ("P_pool", "P_lr", "P_rr"):
        mid = result[name]["objective"]
        require(full <= mid + tolerance(full) and mid <= split + tolerance(split), f"Objective ordering: {name}")
    return result


def readings(graph: Record, text: str, action: Action) -> Record:
    problem = parse(text)
    alternatives = misread_v3.optima(problem)
    rows = {}
    for reading, (vertex, best) in alternatives.items():
        fixed = misread_v3.solve(problem, reading, action)
        require(fixed is not None, f"Stated optimum infeasible under reading {reading}")
        assert fixed is not None
        excess = fixed[1] - best
        require(excess >= -tolerance(best), "Fixed action improves on alternative optimum")
        distinct = excess > tolerance(best)
        if reading == "iii":
            require(abs(best - graph["objective"]) <= tolerance(best), "Shared reading objective")
            for tested, correct in ((vertex, True), (action, not distinct)):
                b = next(row for row in grade_graph(graph, {"B": tested}, Counter()) if row["id"] == "B")
                require(b["correct"] == correct and not b["violation"], "Shared reading disagrees with grade_graph")
        attribution = [] if vertex == action else misread_v3.consistent(problem, vertex, alternatives)
        require(vertex == action or reading in attribution, "Constructed error misses its own reading")
        rows[reading] = {"objective": best, "first": vertex, "fixed_stated_value": fixed[1], "diagnostic": distinct,
                         "constructed_attribution": attribution}
    require(not misread_v3.attribute(text, action, True), "Stated optimum attributed to a misreading")
    return rows


def summarize(rows: list[Record], signals: list[Record], alternatives: list[Record]) -> Record:
    summary = {}
    for scope in ("all", "pilot"):
        sample = [r for r in rows if scope == "all" or r["pilot"]]
        ids = {r["id"] for r in sample}
        require(len(ids) == len(sample) == (352 if scope == "all" else 32), "Unexpected graph count")
        totals = {name: fsum(r["plans"][name]["objective"] for r in sample) for name in PLANS}
        metrics = {}
        tie_endpoints = {}
        for name in PLANS:
            metrics[name] = bootstrap_clusters([{**r, **r["plans"][name]["delta"],
                                                  "objective": r["plans"][name]["objective"]} for r in sample],
                                                ("objective", *METRICS))
            if name in ("P_pool", "P_lr", "P_rr"):
                tie_endpoints[name] = {label: bootstrap_clusters([
                    {**r, **{k: r["plans"][name]["range"][k][index] for k in METRICS}} for r in sample], METRICS)
                    for index, label in enumerate(("min", "max"))}
        total = totals["P_split"] - totals["P_full"]
        components: Record = {}
        agreement = {}
        for name in ("P_pool", "P_lr", "P_rr"):
            order = (("rounding", "P_pool", "P_full"), ("allocation", "P_split", "P_pool")) if name == "P_pool" else (
                ("allocation", name, "P_full"), ("rounding", "P_split", name))
            components[name] = {}
            for component, left, right in order:
                diff = totals[left] - totals[right]
                units = [{**r, "objective": r["plans"][left]["objective"] - r["plans"][right]["objective"],
                          **{k: r["plans"][left]["delta"][k] - r["plans"][right]["delta"][k] for k in METRICS}}
                         for r in sample]
                components[name][component] = {"sum": diff, "share": diff/total,
                                               "intervals": bootstrap_clusters(units, ("objective", *METRICS))}
            agreement[name] = {"returned": sum(r["plans"]["P_split"]["action"] == r["plans"][name]["action"]
                                               for r in sample),
                               "in_set": sum(r["plans"]["P_split"]["action"] in r["plans"][name]["evaluated_actions"]
                                             for r in sample),
                               "truncated": sum(r["plans"][name]["truncated"] for r in sample)}
        lists = {k: [r["id"] for r in signals if r["id"] in ids and r[k]]
                 for k in ("initial", "exact_positive", "partial_positive", "clue")}
        diagnostics = {k: sum(r["readings"][k]["diagnostic"] for r in alternatives if r["id"] in ids)
                       for k in misread_v3.READINGS}
        paths = Counter((r["split"], r["profile"], r["seed"]) for r in sample)
        require(len(paths) == 16 and (scope == "pilot" or set(paths.values()) == {22}), "Demand path grouping")
        if scope == "pilot":
            require(set(lists["clue"]) == PILOT_CLUES, "Pilot residual clue list changed")
        summary[scope] = {"graphs": len(ids), "paths": len(paths), "totals": totals, "metrics": metrics,
                          "components": components, "agreement": agreement, "clue_graphs": lists,
                          "tie_endpoints": tie_endpoints,
                          "full_alternative_vertex": sum(r["plans"]["P_full"]["action"] !=
                                                         r["plans"]["P_full"]["returned_vertex"] for r in sample),
                          "diagnostic": diagnostics}
    return summary


def run(out: Path) -> Record:
    config = load_config("v3")
    graphs = load_graphs(config)
    pilot = {task.graph for task in plan(config, "pilot", "S")}
    directory, files = verified_manifest(config, "ablation")
    cases = {r["id"]: r for r in read_jsonl(verify_file(directory, files, "cases.jsonl.gz")) if r["arm"] == "I5"}
    directory, files = verified_manifest(config, "prompts")
    texts = {r["id"]: r["prompt"] for r in read_jsonl(verify_file(directory, files, prompt_file("I5")))}
    require(len(graphs) == len(cases) == len(texts) == 352, "Missing input graphs")
    rows: list[Record] = []
    signals: list[Record] = []
    diagnostics: list[Record] = []
    out.mkdir(parents=True, exist_ok=False)
    for graph, env in cast(Iterator[tuple[Record, Any]], _replay(graphs, set(cases))):
        key = graph["id"]
        try:
            signal = clues(graph["observation"])
            plans = decomposition(graph, cases[key], Consequences(env, graph, Counter()))
            errors = readings(graph, texts[key], cases[key]["planner"])
        except Exception as exc:
            failure = {"id": key, "completed": len(rows), "error": str(exc)}
            (out / "failure.json").write_bytes(canonical(failure) + b"\n")
            raise LlmError(f"{key} after {len(rows)} completed graphs: {exc}") from exc
        meta = {**{k: graph[k] for k in ("id", "split", "profile", "seed")}, "pilot": key in pilot}
        rows.append({**meta, "plans": plans})
        signals.append({"id": key, **signal})
        diagnostics.append({"id": key, "readings": errors})
        if len(rows) % 16 == 0:
            print(f"{len(rows)}/352 graphs", flush=True)
    summary = summarize(rows, signals, diagnostics)
    for name, data in zip(FILES, (rows, signals, diagnostics), strict=True):
        write_gzip(out / name, b"".join(canonical(r)+b"\n" for r in data))
    (out / "summary.json").write_bytes(canonical(summary)+b"\n")
    (out / "manifest.json").write_bytes(canonical({"algorithm": "SHA256", "files": {
        name: digest(out/name) for name in (*FILES, "summary.json")}})+b"\n")
    return {"graphs": len(rows), "pilot": len(pilot)}


def replay(root: Path) -> Record:
    manifest = json.loads((root / "manifest.json").read_bytes())
    files = manifest["files"]
    require(manifest["algorithm"] == "SHA256" and set(files) == {*FILES, "summary.json"}
            and {p.name for p in root.iterdir()} == {*files, "manifest.json"}, "Amendment archive file set")
    rows, signals, diagnostics = (list(read_jsonl(verify_file(root, files, name))) for name in FILES)
    graphs = load_graphs(load_config("v3"))
    by_id = {g["id"]: g for g in graphs}
    ids = set(by_id)
    for group in (rows, signals, diagnostics):
        require(len(group) == len(ids) and {r["id"] for r in group} == ids, "Amendment graph keys")
    for signal in signals:
        key = signal["id"]
        require(signal == {"id": key, **clues(by_id[key]["observation"])}, f"Clue reconstruction: {key}")
    fresh = canonical(summarize(rows, signals, diagnostics)) + b"\n"
    require(verify_file(root, files, "summary.json").read_bytes() == fresh,
            "Amendment summary differs from per-graph evidence")
    return {"graphs": len(rows), "pilot": sum(r["pilot"] for r in rows), "solves": 0, "accepted": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run").add_argument("--out", type=Path, required=True)
    commands.add_parser("replay").add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.out) if args.command == "run" else replay(args.root), indent=2))
