"""Offline gates for the registered information interventions. Run as a module to build the evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import Counter
from collections.abc import Iterator
from fractions import Fraction
from pathlib import Path
from types import ModuleType
from typing import Any, cast

from ..ablation import substitute
from ..consequence import Consequences
from ..planner import Record, scenarios, tolerance, window
from ..scoring import answer_map
from . import reader, reader_v3
from .ablation_optima import LIMIT, combine, fixed_cost, models, optimum, ties
from .data import PROTOCOLS, ROOT, LlmError, canonical, digest, load_config, read_jsonl, verified_manifest, verify_file
from .independent_reading import PROGRAM, load_program
from .rules_v3 import SHARED_CAPACITY, SHARED_CARBON, SKU_CAPACITY, SKU_CARBON
from .score import _replay
from .score_v3 import METRICS, delta_pp, evaluate, paired, pilot_references
from .statement import prompt_file, read_gzip, write_gzip
from .statement_check import load_graphs
from .statement_v3 import ARMS, export, payload

CASES = "cases.jsonl.gz"
SUMMARY = "summary.json"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise LlmError(message)


def pilot_sources() -> Record:
    folder = PROTOCOLS["v2"].root / "pilot_S"
    result = {}
    for key, name in (("v2_responses", "responses.jsonl"), ("v2_pilot_manifest", "manifest_pilot_S.json")):
        path = folder / name
        result[key] = path.relative_to(ROOT).as_posix()
        result[key + "_sha256"] = digest(path)
    return result


def verified_text(graphs: list[Record], directory: Path) -> dict[str, dict[str, str]]:
    manifest = json.loads((directory / "manifest.json").read_bytes())
    require(set(manifest["files"]) == {prompt_file(arm) for arm in ARMS}, "A1 prompt file set")
    result = {}
    for arm in ARMS:
        name = prompt_file(arm)
        path = verify_file(directory, manifest["files"], name)
        data = read_gzip(path)
        require(hashlib.sha256(data).hexdigest() == manifest["content"][name] and data == payload(graphs, arm),
                f"A1 regenerated content: {arm}")
        rows = list(read_jsonl(path))
        require(len(rows) == manifest["prompts"][arm] == len(graphs) == 352, f"A1 expected 352 {arm} prompts")
        result[arm] = {r["id"]: r["prompt"] for r in rows}
    return result


def text_checks(graph: Record, arm: str, text: str, original: str) -> Record:
    obs = graph["observation"]
    state = reader_v3.parse(text).state if arm == "I5" else reader.parse(text).state
    true = reader.parse(original)
    expected = obs if arm == "I5" else substitute(obs, arm)
    require(all(state[k] == expected[k] for k in obs), f"A2 {arm} stated fields")
    restore = text.splitlines()
    old = original.splitlines()
    if arm == "I5":
        require(all(s not in text for s in (SHARED_CAPACITY, SHARED_CARBON)), "A2 shared constraints")
        for new, shared in ((SKU_CAPACITY, SHARED_CAPACITY), (SKU_CARBON, SHARED_CARBON)):
            require(restore.count(new) == 1, "A1 changed constraint")
            restore[restore.index(new)] = shared
        extra = (" (capacity_by_sku) = ", " (carbon_by_sku) = ")
        restore = [line for line in restore if not any(label in line for label in extra)]
    else:
        labels = ([" (pipeline) = "] if arm == "I1" else
                  [" (forecast) = ", "Demand scenarios (scenario, offset, SKU) = "])
        for label in labels:
            index = next(i for i, line in enumerate(old) if label in line)
            require(label in restore[index], "A1 edited label")
            restore[index] = old[index]
        if arm == "I1":
            require(all(q == 0 for row in state["pipeline"] for q in row), "A2 pipeline")
        else:
            demand = reader.parse(text).demand
            require(all(row == obs["public"]["base_mean"] for row in state["forecast"])
                    and demand == scenarios(expected).tolist() and demand != true.demand, "A2 forecast or scenarios")
    require("\n".join(restore) == original, "A1 changes outside registered text")
    initial = obs["t"] == 0 and obs["public"]["initial_pipeline"] == obs["pipeline"]
    return {"initial_equal": initial,
            "initial_window": initial and any(any(row) for row in obs["pipeline"][:window(obs)]),
            "equal_forecast_rows": sum(row == obs["public"]["base_mean"] for row in obs["forecast"]),
            "forecast_rows": len(obs["forecast"]), "history": "history" in state, "forecast_alpha": "forecast_alpha"
            in state["public"]}


def solve_case(graph: Record, arm: str, text: str, original: str, saved: Record, program: ModuleType,
               compare: Consequences) -> Record:
    clues = text_checks(graph, arm, text, original)
    problems = models(graph["observation"], arm)
    plans = [optimum(m) for m in problems]
    reference = combine(plans)
    best = sum(m.value(ref) for m, ref in zip(problems, plans, strict=True))
    require(reference[0] == saved["action"], f"A5 recomputed={reference[0]}, archived={saved['action']}")
    if arm == "I5":
        sku = reader_v3.parse(text)
        for i, m in enumerate(problems):
            require(sku.state["capacity_by_sku"][i] == m.obs["public"]["capacity"]
                    and sku.state["carbon_by_sku"][i] == m.obs["carbon_remaining"], "A2 printed allocation")
        read_plan, value = reader_v3.optimize(sku)
        exact = reader_v3.exact_cost(sku, read_plan)
        exact_reference = reader_v3.exact_cost(sku, reference)
    else:
        full = reader.parse(text)
        read_plan, value = reader.optimize(full)
        exact = reader.exact_cost(full, read_plan)
        exact_reference = reader.exact_cost(full, reference)
    fixed = fixed_cost(problems, read_plan[0])
    require(exact == exact_reference and abs(float(exact) - best) <= tolerance(best)
            and abs(value - best) <= tolerance(best) and fixed is not None and abs(fixed - best) <= tolerance(best),
            f"A3 text={value}, model={best}, exact={exact}, reference={exact_reference}, fixed={fixed}")
    found = ties(problems, plans)
    independent = None
    if arm != "I5":
        parsed, _ = program.parse(text)
        result = program.solve_problem(program.Problem(parsed))
        independent = {"exact": str(result["cost"]), "ties": sorted(result["matrices"])}
        require(independent["ties"] == found and result["cost"] == exact,
                f"A4 independent={independent}, enumeration={found}, reader={exact}")
    gold = answer_map(graph)["B"]
    gold_cost = fixed_cost(problems, gold)
    outcomes = []
    for action in found:
        comparison = compare.compare(action)
        outcomes.append({"action": action, "status": comparison["status"],
                         "actual": {k: comparison["actual"][k] for k in METRICS} if comparison["actual"] else None})
    ranges = {}
    for k in METRICS:
        values = [r["actual"][k] for r in outcomes if r["actual"] is not None]
        ranges[k] = [min(values), max(values)] if values else None
    return {"id": graph["id"], "arm": arm, "clues": clues, "unchanged": text == original, "objective": best,
            "reader_value": value, "exact": str(exact), "reference_exact": str(exact_reference),
            "fixed_reader_value": fixed, "reader_action": read_plan[0], "planner": reference[0],
            "archived_action": saved["action"], "gold": gold, "gold_fixed": gold_cost,
            "gold_optimal": gold_cost is not None and abs(gold_cost - best) <= tolerance(best),
            "truncated": len(found) == LIMIT, "ties": found, "outcomes": outcomes, "ranges": ranges,
            "independent": independent}


def rehearse(graph: Record, case: Record, saved: Record, v2: Record, compare: Consequences,
             counts: Counter[str]) -> Record:
    arm = case["arm"]
    trials = {}
    for name in ("planner", "gold"):
        model = {"status": "ok", "parsed": case[name]}
        scored = paired(graph, arm, case, model, v2, compare, counts)
        trials[name] = scored["effects"]["model_minus_planner"]
    expected = delta_pp(saved["consequence"]["delta"])
    bad = evaluate(graph, arm, case, {"status": "ok", "parsed": [[-1]]}, compare, counts)
    failure = evaluate(graph, arm, case, {"status": "parse_failure"}, compare, counts)
    require(all(trials["planner"][k] == 0 and abs(trials["gold"][k] + expected[k]) <= 1e-9 for k in METRICS)
            and bad["violation"] is True and failure["classification"] == "parse_failure", "A7 constructed responses")
    return {"paired": trials, "archived_delta": expected, "violation": bad["violation"],
            "parse_failure": failure["classification"]}


def summarize(rows: list[Record]) -> Record:
    report = {}
    for arm in ARMS:
        part = [r for r in rows if r["arm"] == arm]
        require(len({r["id"] for r in part}) == len(part) == 352, "Incomplete graph-arm evidence")
        for r in part:
            best = r["objective"]
            require(r["exact"] == r["reference_exact"] and all(abs(v - best) <= tolerance(best) for v in
                    (float(Fraction(r["exact"])), r["reader_value"], r["fixed_reader_value"])), "A3 saved values")
            require(r["planner"] == r["archived_action"] and r["ties"] and r["truncated"] == (len(r["ties"]) == LIMIT)
                    and (r["reader_action"] in r["ties"] or r["truncated"]), "A5/A6 saved actions")
            if arm != "I5":
                require(r["independent"] == {"exact": r["exact"], "ties": r["ties"]}, "A4 saved independent result")
            require([v["action"] for v in r["outcomes"]] == r["ties"], "A6 tie outcomes")
            for k in METRICS:
                values = [v["actual"][k] for v in r["outcomes"] if v["actual"] is not None]
                require(r["ranges"][k] == ([min(values), max(values)] if values else None), "A6 outcome range")
            if r["pilot"]:
                check = r["rehearsal"]
                require(check["violation"] and check["parse_failure"] == "parse_failure" and all(
                    check["paired"]["planner"][k] == 0 and abs(check["paired"]["gold"][k] + check["archived_delta"][k])
                    <= 1e-9 for k in METRICS), "A7 saved rehearsal")
        pilot = [r for r in part if r["pilot"]]
        require(len(pilot) == 32, "Pilot evidence count")
        report[arm] = {"parsed": len(part), "objective_agreement": len(part), "reader_optimal": len(part),
                       "archived_planner_matches": len(part), "reader_equals_planner": sum(
                           r["reader_action"] == r["planner"] for r in part),
                       "unchanged": sum(r["unchanged"] for r in part),
                       "gold_optimal": sum(r["gold_optimal"] for r in part),
                       "tie_sizes": dict(sorted(Counter(str(len(r["ties"])) for r in part).items())),
                       "truncated": [r["id"] for r in part if r["truncated"]], "pilot_rehearsals": len(pilot),
                       "pilot_unchanged": sum(r["unchanged"] for r in pilot),
                       "pilot_reader_equals_planner": sum(r["reader_action"] == r["planner"] for r in pilot),
                       "pilot_gold_optimal": sum(r["gold_optimal"] for r in pilot),
                       "clues": {k: sum(r["clues"][k] for r in part) for k in part[0]["clues"]},
                       "pilot_initial_window": [r["id"] for r in pilot if r["clues"]["initial_window"]]}
    return {"graphs": 352, "graph_arms": len(rows), "arms": report}


def _compare_value(saved: Any, fresh: Any, path: str, absolute: float = 1e-9) -> None:
    require(type(saved) is type(fresh), f"{path}: types {type(saved).__name__} and {type(fresh).__name__}")
    if isinstance(saved, dict):
        require(saved.keys() == fresh.keys(), f"{path}: differing keys {saved.keys() ^ fresh.keys()}")
        for key in sorted(saved):
            _compare_value(saved[key], fresh[key], f"{path}.{key}", absolute)
    elif isinstance(saved, list):
        require(len(saved) == len(fresh), f"{path}: lengths {len(saved)} and {len(fresh)}")
        for i, (left, right) in enumerate(zip(saved, fresh, strict=True)):
            _compare_value(left, right, f"{path}[{i}]", absolute)
    elif isinstance(saved, float):
        require(abs(saved - fresh) <= absolute, f"{path}: frozen {saved}, fresh {fresh}")
    else:
        require(saved == fresh, f"{path}: frozen {saved!r}, fresh {fresh!r}")


def compare_frozen(rows: list[Record], summary: Record) -> Record:
    directory, files = verified_manifest(load_config("v3"), "ablation")
    archive = list(read_jsonl(verify_file(directory, files, CASES)))
    old = {(r["id"], r["arm"]): r for r in archive}
    new = {(r["id"], r["arm"]): r for r in rows}
    require(len(old) == len(archive) and len(new) == len(rows) and old.keys() == new.keys(),
            f"Different graph-arm keys or duplicates: {old.keys() ^ new.keys()}")
    changes = []
    for key in sorted(old):
        left, right = old[key], new[key]
        if left["reader_action"] != right["reader_action"]:
            require(left["reader_action"] in left["ties"] and right["reader_action"] in right["ties"],
                    f"{key}: reader actions differ outside optimal sets")
            changes.append({"id": key[0], "arm": key[1], "frozen": left["reader_action"],
                            "fresh": right["reader_action"]})
            right = dict(right, reader_action=left["reader_action"])
        _compare_value(left, right, str(key))
    expected = json.loads(verify_file(directory, files, SUMMARY).read_bytes())
    counts = []
    for arm in ARMS:
        for field in ("reader_equals_planner", "pilot_reader_equals_planner"):
            subset = [k for k in old if k[1] == arm and (field == "reader_equals_planner" or old[k]["pilot"])]
            for group, value in ((old, expected), (new, summary)):
                require(sum(group[k]["reader_action"] == group[k]["planner"] for k in subset)
                        == value["arms"][arm][field], f"{arm}.{field}: reader count mismatch")
            if expected["arms"][arm][field] != summary["arms"][arm][field]:
                counts.append({"arm": arm, "field": field, "frozen": expected["arms"][arm][field],
                               "fresh": summary["arms"][arm][field]})
                expected["arms"][arm][field] = summary["arms"][arm][field]
    _compare_value(expected, summary, "summary", absolute=0.0)
    require(canonical(expected) == canonical(summary), "Summary serialization differs beyond allowed reader counts")
    return {"graph_arms": len(old), "reader_action_differences": changes, "reader_count_differences": counts}


def run(root: Path) -> Record:
    started = time.monotonic()
    v2 = load_config("v2")
    graphs = load_graphs(v2)
    export(graphs, root / "prompts")
    texts = verified_text(graphs, root / "prompts")
    old_dir, files = verified_manifest(v2, "prompts")
    originals = {r["id"]: r["prompt"] for r in read_jsonl(verify_file(old_dir, files, prompt_file("None")))
                 if r["node_id"] == "B"}
    folder, files = verified_manifest(v2, "evaluation")
    attempts = {r["id"]: r for r in read_jsonl(verify_file(folder, files, "attempts.jsonl.gz")) if r["split"] == "test"}
    refs = pilot_references(pilot_sources())
    archive = PROTOCOLS["v2"].root / "independent_reading"
    program = load_program(verify_file(archive, json.loads((archive / "manifest.json").read_bytes())["files"], PROGRAM))
    rows: list[Record] = []
    counts: Counter[str] = Counter()
    for graph, env in cast(Iterator[tuple[Record, Any]], _replay(graphs, set(originals))):
        key = graph["id"]
        compare = Consequences(env, graph, counts)
        for arm in ARMS:
            require(time.monotonic() - started <= 1800, "A1–A7 wall clock exceeded 30 minutes")
            saved = attempts[key]["ablations"][arm]
            try:
                case = solve_case(graph, arm, texts[arm][key], originals[key], saved, program, compare)
                case["pilot"] = key in refs
                if key in refs:
                    case["rehearsal"] = rehearse(graph, case, saved, refs[key], compare, counts)
            except Exception as exc:
                write_gzip(root / "partial_cases.jsonl.gz", b"".join(canonical(r) + b"\n" for r in rows))
                (root / "failure.json").write_bytes(canonical({"id": key, "arm": arm, "completed": len(rows),
                                                              "seconds": time.monotonic() - started,
                                                              "error": str(exc)}) + b"\n")
                raise LlmError(f"{key} {arm} after {len(rows)} completed cases: {exc}") from exc
            rows.append(case)
        if len(rows) % 48 == 0:
            print(f"{len(rows) // 3}/352 graphs; {time.monotonic() - started:.1f} seconds", flush=True)
    summary = summarize(rows)
    out = root / "ablation"
    out.mkdir(exist_ok=False)
    write_gzip(out / CASES, b"".join(canonical(r) + b"\n" for r in rows))
    (out / SUMMARY).write_bytes(canonical(summary) + b"\n")
    (out / "manifest.json").write_bytes(canonical({"algorithm": "SHA256", "files": {
        name: digest(out / name) for name in (CASES, SUMMARY)}}) + b"\n")
    require(time.monotonic() - started <= 1800, "A1–A7 wall clock exceeded 30 minutes")
    comparison = compare_frozen(rows, summary)
    return {**summary, "frozen_comparison": comparison}


def replay(root: Path) -> Record:
    config = load_config("v3")
    directory, files = verified_manifest(config, "ablation")
    if directory.resolve() != (root / "ablation").resolve():
        raise LlmError("Evidence directory mismatch")
    prompts, _ = verified_manifest(config, "prompts")
    verified_text(load_graphs(config), prompts)
    pilot_references(config["sources"])
    summary = summarize(list(read_jsonl(verify_file(directory, files, CASES))))
    require(json.loads(verify_file(directory, files, SUMMARY).read_bytes()) == summary, "Saved summary mismatch")
    return {"accepted": True, "graphs": summary["graphs"], "graph_arms": summary["graph_arms"], "solves": 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=PROTOCOLS["v3"].root,
                        help="fresh output directory for a full offline replication")
    print(json.dumps(run(parser.parse_args().out), indent=2))
