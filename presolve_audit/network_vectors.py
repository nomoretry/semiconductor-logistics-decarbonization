"""Measure on/off network plan differences at the archived settings."""
import json
from pathlib import Path

from presolve_audit import network
from presolve_audit.core import OUT, PLAN_TOLERANCE, check, sha


def measure(output):
    source = OUT / "continuation_records.jsonl"
    records = []

    def collect(row):
        on, off = row["on"], row["off"]
        differences = row["component_max_abs_diff"]
        item = dict(id=row["id"], gap=row["gap"], component_max_abs_diff=differences,
                    max_abs_diff=max(differences.values()), objective_off_minus_on=off["objective"]-on["objective"])
        for mode, side in (("on", on), ("off", off)):
            item[mode] = {k: side[k] for k in ("objective", "action", "calls")}
        records.append(item)

    check(not output.exists(), "existing network vector output")
    for name in ("asml", "marvell"):
        inputs = network.run(name, 0.001, {}, emit=collect, vectors_only=True)
        network.run(name, 1e-6, inputs, emit=collect, vectors_only=True)
    check(len(records) == 32, "network vector comparison count")
    with output.open("x", encoding="utf-8", newline="\n") as file:
        json.dump(dict(records_sha256=sha(source), plan_tolerance=PLAN_TOLERANCE, pairs=records),
                  file, indent=2, allow_nan=False)
        file.write("\n")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="write the measurements to a new file")
    measure(parser.parse_args().output)
