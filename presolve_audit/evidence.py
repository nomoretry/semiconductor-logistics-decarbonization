"""Recompute classifications and claim intervals without invoking an optimizer."""
from collections import Counter
from math import isfinite

from presolve_audit import freight, network
from presolve_audit.core import OUT, PLAN_TOLERANCE, SPEC, check, classify, guarded_path, read, reproduction, sha
from presolve_audit.tree import lines


def load_checkpoint(directory):
    checkpoint = read(directory / "r1_checkpoint.json")
    for name in ("execution.json", "records.jsonl", "calls.jsonl"):
        check(sha(guarded_path(directory, name)) == checkpoint["sha256"][name], name + " checkpoint SHA256")
    rows = list(lines(directory / "records.jsonl"))
    comparisons = [r for r in rows if r["kind"] == "comparison"]
    check(all(r["layer"] == "R1" for r in rows) and len({r["id"] for r in comparisons}) == len(comparisons) == 10493,
          "R1 checkpoint coverage")
    historical = Counter(map(classify, comparisons))
    historical["time_limited"] += historical.pop("uncheckable", 0)
    check(historical == checkpoint["categories"], "R1 checkpoint classifications")
    refs = [r for r in rows if r["kind"] == "reference"]
    check(len(refs) == 50 and all(reproduction(r["original"], r["on"], r["purpose"]) for r in refs),
          "R1 checkpoint reproduction")
    return checkpoint, rows


def bundle_files(after_r1):
    base = ("records.jsonl", "calls.jsonl", "execution.json")
    continuation = ("r1_checkpoint.json", *("continuation_" + k for k in base)) if after_r1 else ()
    return (*base, *continuation, "summary.json")


def attach_network_vectors(rows, vectors, records_sha256):
    check(vectors["records_sha256"] == records_sha256, "network vector source")
    check(vectors["plan_tolerance"] == PLAN_TOLERANCE, "network vector tolerance")
    pairs = {(r["id"], r["gap"]): r for r in vectors["pairs"]}
    keys = [(r["id"], r["gap"]) for r in rows if r["layer"] == "network" and r["kind"] == "comparison"]
    check(set(keys) == pairs.keys() and len(keys) == len(pairs) == len(vectors["pairs"]), "network vector coverage")
    result = []
    for r in rows:
        if r["layer"] == "network" and r["kind"] == "comparison":
            v = pairs[r["id"], r["gap"]]
            for mode in ("on", "off"):
                check(all(v[mode][k] == r[mode][k] for k in ("objective", "action")), "network vector plan identity")
                check([c["presolve"] for c in v[mode]["calls"]] == [c["presolve"] for c in r[mode]["calls"]],
                      "network vector presolve")
            check(v["objective_off_minus_on"] == r["off"]["objective"] - r["on"]["objective"], "vector objective")
            diffs = v["component_max_abs_diff"]
            check(diffs.keys() == {"ship", "act", "air_res", "air_spot", "order", "reserve", "inv", "back"}
                  and all(isfinite(d) and d >= 0 for d in diffs.values())
                  and max(diffs.values()) == v["max_abs_diff"], "vector maximum")
            r = dict(r, component_max_abs_diff=diffs)
        result.append(r)
    return result


def summarize(rows, execution):
    layers = {}
    for layer in ("R1", "network", "F1"):
        items = [r for r in rows if r["layer"] == layer]
        comparisons = [r for r in items if r["kind"] == "comparison"]
        checks = [r for r in items if r["kind"] == "reference"]
        classes = Counter(classify(r) for r in comparisons)
        by_group = {}
        for r in comparisons:
            group = r.get("purpose", r.get("group", str(r.get("gap", ""))))
            by_group.setdefault(group, Counter())[classify(r)] += 1
        exact = sum(reproduction(r["original"], r["on"], r["purpose"]) for r in checks)
        reproduced = sum(all(r["archive_checks"].values()) for r in comparisons if r.get("archive_checks"))
        reproduced += sum(not r["archive_differences"] for r in comparisons if "archive_differences" in r)
        ids = {r["id"] for r in comparisons}
        layers[layer] = dict(objects=len(ids), paired_settings=len(comparisons), classifications=dict(classes),
                             by_group=by_group, reference_checks=len(checks), reference_exact=exact,
                             archive_reproductions=reproduced, execution=execution[layer])
        if layer == "R1":
            layers[layer]["unchecked_archived_optima"] = sorted(
                r["id"] for r in comparisons if classify(r) == "uncheckable" and r["on"]["status"] == "optimal"
            )
    networks = [r for r in rows if r["layer"] == "network" and r["kind"] == "comparison"]
    fleet = [r for r in rows if r["layer"] == "F1" and r["kind"] == "comparison"]
    margins = None
    for r in fleet:
        if "diesel_archived" in r and r["off"]["objective"] is not None:
            margins = dict(off_incumbent_minus_on_bound=r["off"]["objective"]-r["on"]["dual_bound"],
                           off_bound_minus_archived_A=None if r["off"]["dual_bound"] is None
                           else r["off"]["dual_bound"]-r["diesel_archived"],
                           on_bound_minus_archived_A=r["on"]["dual_bound"]-r["diesel_archived"])
    issues = []
    for r in rows:
        if r["kind"] != "comparison":
            continue
        category = classify(r)
        if category.startswith(("false_", "bound_")) or category in ("replay_failure", "undetermined"):
            issues.append(dict(id=r["id"], layer=r["layer"], category=category, gap=r.get("gap"),
                               objectives=[r[m]["objective"] for m in ("on", "off")], direct=r.get("direct")))
    return dict(layers=layers, network_claims=network.claims(networks), diesel_margins=margins,
                yard_fixed_interval=freight.yard(fleet), findings=issues)


def verify(directory=OUT):
    manifest = read(directory / "manifest.json")
    check(manifest["protocol_sha256"] == sha(SPEC), "protocol SHA256")
    after_r1 = manifest.get("after_r1", False)
    for name in bundle_files(after_r1):
        check(sha(guarded_path(directory, name)) == manifest["sha256"][name], name + " SHA256")
    prefix = "continuation_" if after_r1 else ""
    rows = load_checkpoint(directory)[1] if after_r1 else []
    new = list(lines(directory / (prefix+"records.jsonl")))
    if "network_vectors.json" in manifest["sha256"]:
        vector_path = guarded_path(directory, "network_vectors.json")
        check(sha(vector_path) == manifest["sha256"][vector_path.name], "network vectors SHA256")
        new = attach_network_vectors(new, read(vector_path), manifest["sha256"][prefix+"records.jsonl"])
    if after_r1:
        check(all(r["layer"] in ("network", "F1") for r in new), "unexpected continuation layer")
        check(len(new) == len({(r["layer"], r["id"], r.get("gap")) for r in new}), "duplicate continuation setting")
    summary = summarize(rows + new, read(directory / (prefix+"execution.json")))
    check(summary == read(directory / "summary.json"), "summary replay")
    calls = list(lines(directory / "calls.jsonl"))
    if after_r1:
        calls.extend(lines(directory / "continuation_calls.jsonl"))
    for call in calls:
        if "options" in call:
            check(call["options"]["presolve"] is (call["side"] == "on"), "SciPy option replay")
        else:
            expected = {"on": "choose", "off": "off", "direct_on": "on", "direct_off": "off"}
            check(call["presolve"] == expected[call["side"]], "HiGHS option replay")
    return summary
