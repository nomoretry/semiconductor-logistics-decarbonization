"""Score observed and constructed dispatches against paired substituted and full-information references."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from statistics import mean, median
from typing import Any, cast

import numpy as np

from ..consequence import Consequences
from ..eval_statistics import BOOTSTRAP_REPLICATES, BOOTSTRAP_SEED, bootstrap_clusters
from ..planner import AuditFailure, Record, SolveFailure, tolerance
from ..scoring import answer_map, grade_graph
from .ablation_optima import Action, fixed_cost, models
from .amendment_v3 import clues
from .data import (
    PROTOCOLS,
    ROOT,
    TERMINAL,
    LlmError,
    Task,
    canonical,
    digest,
    load_config,
    plan,
    read_jsonl,
    records_for_tasks,
    root_lock,
    verified_manifest,
    verify_file,
)
from .misread_v3 import attribute
from .score import _journal_costs, _replay
from .statement import write_gzip
from .statement_check import load_graphs
from .statement_v3 import ARMS
from .transport import Ledger

METRICS = ("cost", "fill_rate", "emissions")
COMPARISONS = ("model", "planner", "v2_none", "reference", "model_minus_planner", "model_minus_v2_none")


def pilot_references(sources: Record) -> dict[str, Record]:
    v2 = PROTOCOLS["v2"].root
    for name in ("v2_responses", "v2_pilot_manifest"):
        path = ROOT / sources[name]
        if digest(path) != sources[name + "_sha256"]:
            raise LlmError(f"Frozen v2 source mismatch: {name}")
    manifest = ROOT / sources["v2_pilot_manifest"]
    for filename, expected in json.loads(manifest.read_bytes())["files"].items():
        if digest(manifest.parent / filename) != expected:
            raise LlmError(f"Frozen v2 pilot artifact mismatch: {filename}")
    tasks = plan(load_config("v2"), "pilot", "S")
    rows = records_for_tasks(v2, tasks)
    if len(rows) != len(tasks) or any(row["status"] != "ok" for row in rows.values()):
        raise LlmError("Frozen pilot responses differ from v2 request hashes or status")
    return {task.graph: rows[task.custom_id] for task in tasks if task.context == "None"}


def delta_pp(delta: Record | None) -> Record:
    return {k: (None if delta is None else delta[k] * (100 if k == "fill_rate" else 1)) for k in METRICS}


def difference(left: Record, right: Record) -> Record:
    return {k: left[k] - right[k] if left[k] is not None and right[k] is not None else None for k in METRICS}


def evaluate(graph: Record, arm: str, evidence: Record, response: Record | None,
             compare: Consequences, counts: Counter[str]) -> Record:
    status = response["status"] if response else "missing"
    action = response["parsed"] if response and status == "ok" else None
    result: Record = {"status": status, "action": action, "classification": status, "stated_optimal": None,
                      "stated_excess": None, "true_optimal": None, "violation": None, "delta": delta_pp(None)}
    if status != "ok":
        return result
    try:
        _evaluate_action(graph, arm, evidence, action, result, compare, counts)
    except AuditFailure:
        raise
    except SolveFailure as error:
        result.update(classification="offline_error", error={"type": type(error).__name__, "message": str(error)})
    return result


def _evaluate_action(graph: Record, arm: str, evidence: Record, action: Any, result: Record,
                     compare: Consequences, counts: Counter[str]) -> None:
    grade = next(row for row in grade_graph(graph, {"B": action}, counts) if row["id"] == "B")
    result.update(true_optimal=grade["correct"], violation=grade["violation"])
    well_formed = (isinstance(action, list) and all(isinstance(row, list) and all(type(q) is int for q in row)
                                                     for row in action))
    excess: float | None
    if well_formed and action in evidence["ties"]:
        optimal, excess = True, 0.0
    else:
        value = fixed_cost(models(graph["observation"], arm), cast(Action, action)) if well_formed else None
        excess = None if value is None else value - evidence["objective"]
        optimal = excess is not None and abs(excess) <= tolerance(evidence["objective"])
        if optimal and not evidence["truncated"]:
            raise LlmError("Fixed action contradicts the complete tie set")
        if excess is not None and excess < -tolerance(evidence["objective"]):
            raise LlmError("Fixed action improves on the stored optimum")
    if optimal:
        category = "same" if action == evidence["planner"] else "other_tie"
    else:
        category = "stated_infeasible" if excess is None else "suboptimal"
    if grade["violation"]:
        category = "true_violation"
    result.update(classification=category, stated_optimal=optimal, stated_excess=excess)
    if not grade["violation"]:
        result["delta"] = delta_pp(compare.compare(action)["delta"])


def paired(graph: Record, arm: str, evidence: Record, model: Record | None, v2: Record,
           compare: Consequences, counts: Counter[str]) -> Record:
    actions = {"model": model, "planner": {"status": "ok", "parsed": evidence["planner"]},
               "v2_none": v2, "reference": {"status": "ok", "parsed": answer_map(graph)["B"]}}
    judgments = {key: evaluate(graph, arm, evidence, response, compare, counts) for key, response in actions.items()}
    effects = {key: value["delta"] for key, value in judgments.items()}
    for key in ("planner", "v2_none"):
        effects["model_minus_" + key] = difference(effects["model"], effects[key])
    signal = clues(graph["observation"])
    judged = judgments["model"]
    return {**{k: graph[k] for k in ("id", "split", "profile", "seed")}, "arm": arm, "judgments": judgments,
            "I1_clues": signal if arm == "I1" else None,
            "consistent_with_clue": (judged["stated_optimal"] is False and judged["true_optimal"] is True)
            if arm == "I1" and signal["clue"] and judged["stated_optimal"] is not None else None,
            "effects": effects, "tie_ranges": evidence["ranges"], "clue": evidence["clues"]["initial_window"],
            "unchanged": evidence["unchanged"], "response": model, "v2_response": v2}


def describe(rows: list[Record], kind: str) -> Record:
    results = [r["judgments"][kind] for r in rows]
    responses = [r["response" if kind == "model" else "v2_response"] for r in rows
                 if kind in ("model", "v2_none") and r["response" if kind == "model" else "v2_response"] is not None]
    charges = [float(r["charged_usd"]) for r in responses if r["charged_usd"] is not None]
    tokens = [r["usage"]["output_tokens"] for r in responses if r["usage"] is not None]
    seconds = [r["seconds"] for r in responses if r["seconds"] is not None]
    return {"graphs": len(rows),
            "terminal": sum(r["status"] in TERMINAL for r in responses),
            "statuses": dict(Counter(r["status"] for r in results)),
            "stated_optimal": sum(r["stated_optimal"] is True for r in results),
            "full_optimal": sum(r["true_optimal"] is True for r in results),
            "true_violations": sum(r["violation"] is True for r in results),
            "classes": dict(Counter(r["classification"] for r in results)),
            "suboptimal_excesses": [r["stated_excess"] for r in results if r["classification"] == "suboptimal"],
            "per_answer_cost_usd": {"mean": mean(charges), "median": median(charges),
                                    "max": max(charges)} if charges else None,
            "output_tokens": {"mean": mean(tokens), "max": max(tokens)} if tokens else None,
            "seconds": {"mean": mean(seconds), "p95": float(np.percentile(seconds, 95))} if seconds else None}


def _effects_by_path(rows: list[Record], keys: tuple[str, ...]) -> Record:
    effects = {}
    for key in keys:
        samples = [{**{k: r[k] for k in ("split", "profile", "seed")}, **r["effects"][key]} for r in rows]
        effects[key] = bootstrap_clusters(samples, METRICS)
    return effects


def _settlements(tasks: list[Task], events: list[Record]) -> list[Record]:
    keys = {(task.phase, task.custom_id, task.request_hash) for task in tasks}
    return [e for e in events if e["event"] == "settle" and (e.get("phase"), e.get("task_key"),
                                                             e.get("request_hash")) in keys]


def _account(tasks: list[Task], events: list[Record]) -> Record:
    journal = _journal_costs(tasks, events, dispatch=True)
    charges = [Decimal(e["charged_usd"]) for e in _settlements(tasks, events)]
    total = sum(charges, Decimal(0))
    if len(charges) != journal["settled_attempts"] or float(total) != journal["settled_usd"]:
        raise LlmError("Per-call costs disagree with the settlement journal")
    return {"calls": journal["settled_attempts"], "journal": journal,
            "per_call_cost_usd": {"mean": float(mean(charges)) if charges else None,
                                  "median": float(median(charges)) if charges else None,
                                  "max": float(max(charges)) if charges else None, "total": str(total)}}


def stage_gate(tasks: list[Task], records: dict[str, Record], events: list[Record],
               committed: Decimal, config: Record) -> Record:
    stage = config["stages"][0]
    first = tasks[:stage["calls"]]
    statuses = Counter(records[t.custom_id]["status"] for t in first if t.custom_id in records)
    terminal = sum(statuses[status] for status in TERMINAL)
    bad = statuses["parse_failure"] + statuses["truncated"]
    tiers = Counter(str(e.get("service_tier")) for e in _settlements(first, events))
    expected = config["arms"]["S"]["request"]["service_tier"]
    passed = (terminal == stage["calls"] and bad <= stage["max_combined_truncations_and_parse_failures"]
              and not (set(tiers) - {"None", expected}) and committed <= Decimal(stage["cumulative_max_usd"]))
    return {"terminal": terminal, "truncated_plus_parse_failures": bad, "service_tiers": dict(tiers),
            "settled_plus_reserved_usd": str(committed), "automatic_pass": passed, "manual_review": "pending"}


def aggregate(rows: list[Record], jobs: list[Task], events: list[Record]) -> Record:
    ids = {r["id"] for r in rows}
    tasks = [t for t in jobs if t.graph in ids]
    paired_keys = ("model_minus_planner", "model_minus_v2_none")
    groups = {name: _effects_by_path([r for r in rows if r["judgments"]["model"]["classification"] == name],
                                     paired_keys) for name in ("same", "other_tie", "suboptimal", "stated_infeasible")}
    feasible = [r for r in rows if r["judgments"]["model"]["classification"] in ("same", "other_tie", "suboptimal")]
    return {"model": {**describe(rows, "model"), **_account(tasks, events)},
            "effects": _effects_by_path(rows, COMPARISONS),
            "paired_by_class": groups, "stated_feasible_only": {"graphs": len(feasible),
                                                                "effects": _effects_by_path(feasible, COMPARISONS)},
            "v2_none": describe(rows, "v2_none"), "reference": describe(rows, "reference"),
            "planner": describe(rows, "planner"), "realized_tie_ranges": {r["id"]: r["tie_ranges"] for r in rows}}


def score_pilot(root: Path, config: Record, phase: str, arm: str, size: str) -> Record:
    if (config["seeds"]["bootstrap"], config["bootstrap_replicates"]) != (BOOTSTRAP_SEED, BOOTSTRAP_REPLICATES):
        raise LlmError("Bootstrap settings differ from the frozen protocol")
    tasks = plan(config, phase, arm, size)
    graphs = load_graphs(config)
    directory, files = verified_manifest(config, "ablation")
    evidence = {(r["id"], r["arm"]): r for r in read_jsonl(verify_file(directory, files, "cases.jsonl.gz"))}
    baseline = pilot_references(config["sources"])
    with root_lock(root):
        records = records_for_tasks(root, tasks)
        jobs: dict[str, list[Task]] = defaultdict(list)
        for task in tasks:
            jobs[task.graph].append(task)
        rows = []
        counts: Counter[str] = Counter()
        for graph, env in cast(Iterator[tuple[Record, Any]], _replay(graphs, set(jobs))):
            compare = Consequences(env, graph, counts)
            for task in jobs[graph["id"]]:
                row = paired(graph, task.context, evidence[task.graph, task.context], records.get(task.custom_id),
                             baseline[task.graph], compare, counts)
                judgment = row["judgments"]["model"]
                if task.context == "I5" and judgment["classification"] in (
                    "suboptimal", "stated_infeasible", "true_violation",
                ):
                    row["consistent_readings"] = attribute(task.body["input"], judgment["action"], False)
                rows.append(row)
        if len(rows) != len(tasks):
            raise LlmError("Incomplete graph replay")
        by_arm = {item: [r for r in rows if r["arm"] == item] for item in ARMS}
        repeated = [r for r in by_arm["I1"] if r["unchanged"] and r["judgments"]["model"]["status"] == "ok"]
        snapshots = {"v2": sorted({r["model"] for r in baseline.values()}),
                     "v3": sorted({r["model"] for r in records.values() if r.get("model")})}
        events = list(read_jsonl(root / "ledger.jsonl"))
        arm_tasks = {a: [t for t in tasks if t.context == a] for a in ARMS}
        offline_errors = sum(j["classification"] == "offline_error" for r in rows for j in r["judgments"].values())
        terminal = sum(r["status"] in TERMINAL for r in records.values())
        complete = terminal == len(tasks) and not offline_errors
        references = {}
        for kind in ("v2_none", "reference"):
            available = {r["id"]: r["judgments"][kind] for r in rows}
            references[kind] = {"graphs": len(available), "actions": {k: j["action"] for k, j in available.items()}}
        result = {"expected": len(tasks), "terminal": terminal, "complete": complete,
                  "status": "complete" if complete else "partial", "offline_errors": offline_errors,
                  "accounting": _account(tasks, events),
                  "service_tiers": dict(Counter(str(e.get("service_tier")) for e in _settlements(tasks, events))),
                  "stage_gate": stage_gate(tasks, records, events, Ledger(root).committed_total(), config),
                  "arms": {a: aggregate(items, arm_tasks[a], events) for a, items in by_arm.items()},
                  "references": references,
                  "I1_without_initial_clue": aggregate([r for r in by_arm["I1"] if not r["clue"]],
                                                        arm_tasks["I1"], events),
                  "I1_without_all_clues": aggregate([r for r in by_arm["I1"] if not r["I1_clues"]["clue"]],
                                                     arm_tasks["I1"], events),
                  "I1_repeat_agreement": {"available": len(repeated), "identical": sum(
                      r["judgments"]["model"]["action"] == r["judgments"]["v2_none"]["action"] for r in repeated)},
                  "snapshots": snapshots, "snapshot_change_in_paired_difference": (
                      snapshots["v2"] != snapshots["v3"] if snapshots["v3"] else None)}
        out = root / "pilot_S"
        out.mkdir(exist_ok=True)
        write_gzip(out / "scores_pilot_S.jsonl.gz", b"".join(canonical(r) + b"\n" for r in rows))
        (out / "summary_pilot_S.json").write_bytes(canonical(result) + b"\n")
        (out / "manifest_pilot_S.json").write_bytes(canonical({"algorithm": "SHA256", "files": {
            name: digest(out/name) for name in ("scores_pilot_S.jsonl.gz", "summary_pilot_S.json")}}) + b"\n")
        return result
