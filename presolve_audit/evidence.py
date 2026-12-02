"""Recompute classifications and claim intervals without invoking an optimizer."""
from collections import Counter

from presolve_audit import freight, network
from presolve_audit.core import OUT, SPEC, check, classify, guarded_path, read, reproduction, sha
from presolve_audit.tree import lines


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
    for name in ("records.jsonl", "calls.jsonl", "execution.json", "summary.json"):
        check(sha(guarded_path(directory, name)) == manifest["sha256"][name], name + " SHA256")
    rows = list(lines(directory / "records.jsonl"))
    summary = summarize(rows, read(directory / "execution.json"))
    check(summary == read(directory / "summary.json"), "summary replay")
    for call in lines(directory / "calls.jsonl"):
        if "options" in call:
            check(call["options"]["presolve"] is (call["side"] == "on"), "SciPy option replay")
        else:
            expected = {"on": "choose", "off": "off", "direct_on": "on", "direct_off": "off"}
            check(call["presolve"] == expected[call["side"]], "HiGHS option replay")
    return summary
