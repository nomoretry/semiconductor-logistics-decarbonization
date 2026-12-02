"""Bounded spawned workers and append-only evidence for the static audit."""
import argparse
import ctypes
import json
import multiprocessing
import os
import random
import tempfile
import time
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from datetime import datetime
from pathlib import Path

import numpy as np

from presolve_audit import core, evidence, freight, network, tree
from presolve_audit.core import OUT, ROOT, SPEC, check, classify, decide, guarded_path, reproduction, sha

SCRATCH = None


def native_scalar(value):
    if isinstance(value, np.generic):
        native = value.item()
        if not isinstance(native, np.generic):
            return native
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), default=native_scalar)


def append(path, value):
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(dump(value) + "\n")


def progress(message):
    print(datetime.now().astimezone().isoformat(), message, flush=True)


def emit(row):
    append(SCRATCH / f"rows-{os.getpid()}.jsonl", dict(kind="comparison", **row))


def trace(call):
    append(SCRATCH / f"calls-{os.getpid()}.jsonl", call)


def init(scratch):
    global SCRATCH
    SCRATCH = scratch
    check(Path.cwd() == ROOT, "worker directory")
    core.TRACE = trace


def work(job):
    kind, *args = job
    if kind == "network":
        return network.run(*args, emit=emit)
    if kind == "sensitivity":
        return freight.sensitivity(emit)
    if kind == "fixed":
        return freight.fixed(*args, emit=emit)
    if kind == "diesel":
        return freight.diesel(*args, emit=emit)
    item, mode, fresh = args
    built = tree.reconstruct(item)
    row = dict(id=item["id"], layer="R1", study=item["study"], key=item["key"], purpose=item["purpose"],
               kind=kind)
    if kind == "reference":
        on, _ = tree.solve_side(item, "on", built)
        row.update(on=on, original=item["original"])
    else:
        started = time.monotonic()
        on = fresh if fresh is not None else item["original"]
        if mode == "both" and fresh is None:
            on, _ = tree.solve_side(item, "on", built)
        off, capture = tree.solve_side(item, "off", built)
        row.update(on=on, off=off, wall_seconds=time.monotonic()-started,
                   off_seconds=sum(c["seconds"] for c in off["calls"]))
        decide(row, capture)
    append(SCRATCH / f"rows-{os.getpid()}.jsonl", row)


class LayerStop(Exception):
    pass


class Ledger:
    def __init__(self, scratch, prefix=""):
        self.scratch, self.prefix = scratch, prefix
        self.rows = []
        self.offsets = {}
        self.last = time.monotonic()
        self.errors = Counter()
        self.completed = Counter()
        self.sources = {}

    def drain(self):
        for path in self.scratch.glob("*.jsonl"):
            is_row = path.name.startswith("rows-")
            with path.open("rb") as f:
                f.seek(self.offsets.get(path, 0))
                block = f.read()
            end = block.rfind(b"\n") + 1
            if end == 0:
                continue
            self.offsets[path] = self.offsets.get(path, 0) + end
            name = "records.jsonl" if is_row else "calls.jsonl"
            with guarded_path(OUT, self.prefix + name).open("ab") as out:
                out.write(block[:end])
            if is_row:
                for line in block[:end].splitlines():
                    row = json.loads(line)
                    self.rows.append(row)
                    if row["kind"] == "comparison":
                        self.completed[row["layer"]] += 1
                        if classify(row) in ("false_infeasible_on", "false_optimum_on"):
                            self.errors[row["layer"]] += 1


class Layer:
    def __init__(self, name, seconds, ledger, global_end):
        self.name, self.ledger = name, ledger
        self.start = time.monotonic()
        self.end = self.start + seconds
        self.global_end = global_end
        self.pool = ProcessPoolExecutor(max_workers=4, mp_context=multiprocessing.get_context("spawn"),
                                        initializer=init, initargs=(ledger.scratch,))

    def guard(self):
        self.ledger.drain()
        now = time.monotonic()
        if now >= self.global_end - 5:
            raise RuntimeError("aggregate wall budget")
        if now >= self.end - 3:
            raise LayerStop("layer wall limit")
        if self.ledger.errors[self.name] > 20:
            raise LayerStop("21 confirmed on-side errors")
        if now - self.ledger.last >= 900:
            progress(f"{self.name} 已比较 {self.ledger.completed[self.name]} 项设置，层墙钟 {now-self.start:.1f} 秒")
            self.ledger.last = now

    def batch(self, jobs):
        todo = iter(enumerate(jobs))
        inflight, results = {}, {}
        while True:
            self.guard()
            while len(inflight) < 4:
                item = next(todo, None)
                if item is None:
                    break
                index, job = item
                inflight[self.pool.submit(work, job)] = index
            if not inflight:
                break
            done, _ = wait(inflight, timeout=1.0, return_when=FIRST_COMPLETED)
            for future in done:
                results[inflight.pop(future)] = future.result()
        self.ledger.drain()
        return [results[i] for i in sorted(results)]

    def close(self, interrupted):
        if interrupted:
            for proc in self.pool._processes.values():
                if proc.is_alive():
                    proc.terminate()
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.ledger.drain()


def r1(layer):
    jobs = tree.catalogue()
    reference = random.Random(20261203).sample([j for j in jobs if j["original"]["status"] == "optimal"
                                               and j["original"]["seconds"] < 20], 50)
    layer.batch([("reference", j, "on", None) for j in reference])
    checks = [r for r in layer.ledger.rows if r["kind"] == "reference"]
    failed = sum(not reproduction(r["original"], r["on"], r["purpose"]) for r in checks)
    mode = "both" if failed else "off"
    fresh_on = {r["id"]: r["on"] for r in checks} if failed else {}
    progress(f"R1 开侧复现 {len(checks)-failed}/{len(checks)}，主比较模式 {mode}")
    rng = random.Random(20261203)
    pilot = []
    counts = Counter(j["purpose"] for j in jobs)
    for purpose in tree.ORDER:
        pilot.extend(rng.sample([j for j in jobs if j["purpose"] == purpose], 5))
    ids = {j["id"] for j in pilot}
    layer.batch([("comparison", j, mode, fresh_on.get(j["id"])) for j in pilot])
    trial = [r for r in layer.ledger.rows if r["kind"] == "comparison" and r["id"] in ids]
    estimate = sum(r["off_seconds"] * counts[r["purpose"]] / 5 for r in trial) / 4
    details = dict(pilot_ids=sorted(ids), expected_off_wall_seconds=estimate, fresh_both_sides=bool(failed))
    layer.ledger.sources["R1"] = details
    progress(f"R1 分层试算 {len(pilot)} 个对象；四进程关侧估计 {estimate:.1f} 秒")
    for purpose in tree.ORDER:
        group = [j for j in jobs if j["purpose"] == purpose and j["id"] not in ids]
        layer.batch([("comparison", j, mode, fresh_on.get(j["id"])) for j in group])
        progress(f"R1 {purpose} 比较完成，共 {counts[purpose]} 项")


def networks(layer):
    from network_planning.data import build_network

    names = ("asml", "marvell")
    derived = layer.batch([("network", name, 0.001, {}) for name in names])
    progress("网络规划原 gap 开、关侧完成")
    jobs = [("network", name, 0.000001, fix, [case]) for name, fix in zip(names, derived, strict=True)
            for case in network.objects(name, build_network(name, 12, 16, 7))]
    # All tight-gap inputs are now frozen, so RP, EEV and the remaining pairs are independent.
    jobs.sort(key=lambda job: job[-1][0] not in ("RP", "EEV"))
    layer.batch(jobs)


def fleets(layer):
    fixed, diesel = freight.scope()
    layer.batch([("sensitivity",)])
    progress("车队 C1 完成")
    layer.batch([("fixed", item) for item in fixed])
    progress("车队 C2 完成")
    layer.batch([("diesel", item) for item in diesel])


def write_json(name, data):
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False, default=native_scalar)
    guarded_path(OUT, name).write_text(text+"\n", encoding="utf-8", newline="\n")


def run(deadline, *, after_r1=False, work_dir=None):
    check(Path.cwd() == ROOT, "worktree")
    layers = [("R1", 10800, 10493, r1), ("network", 1800, 32, networks), ("F1", 9000, 22, fleets)]
    prefix = "continuation_" if after_r1 else ""
    base = Path(work_dir) if work_dir is not None else Path(tempfile.gettempdir()) / "presolve_audit"
    scratch = base.resolve() / (prefix + "execution")
    check(not scratch.resolve().is_relative_to(OUT.parent.resolve()), "scratch inside benchmark_results")
    ledger = Ledger(scratch, prefix)
    execution, spent = {}, 0
    if after_r1:
        checkpoint, ledger.rows = evidence.load_checkpoint(OUT)
        prior = checkpoint["wall_seconds"]
        spent = prior["R1"] + prior["network"]
        execution["R1"] = core.read(OUT / "execution.json")["R1"]
        layers = [("network", 1800-prior["network"], 32, networks), ("F1", 9000, 22, fleets)]
    else:
        check(not OUT.exists(), "existing audit evidence")
    check(not scratch.exists(), "existing execution scratch")
    outputs = (prefix+"records.jsonl", prefix+"calls.jsonl", prefix+"execution.json", "summary.json", "manifest.json")
    for name in outputs:
        check(not guarded_path(OUT, name).exists(), "existing output " + name)
    whole = datetime.fromisoformat(deadline)
    remaining = whole.timestamp() - time.time()
    check(remaining > 0, "total deadline exceeded")
    global_end = time.monotonic() + min(21600-spent, remaining)
    OUT.mkdir(exist_ok=after_r1)
    scratch.mkdir(parents=True)
    for name in ("records.jsonl", "calls.jsonl"):
        guarded_path(OUT, prefix+name).touch(exist_ok=False)
    keep_awake = ctypes.windll.kernel32.SetThreadExecutionState
    keep_awake(0x80000001)
    try:
        for name, seconds, scope, fn in layers:
            layer = Layer(name, seconds, ledger, global_end)
            reason, interrupted = None, True
            try:
                progress(f"{name} 开始，层上限 {seconds} 秒")
                fn(layer)
                interrupted = False
            except LayerStop as exc:
                reason = str(exc)
            except Exception as exc:
                reason = f"{type(exc).__name__}: {exc}"
                raise
            finally:
                layer.close(interrupted)
                rows = [r for r in ledger.rows if r["layer"] == name and r["kind"] == "comparison"]
                execution[name] = dict(wall_seconds=time.monotonic()-layer.start, planned_settings=scope,
                                       remaining_settings=scope-len(rows), last_completed=rows[-1]["id"] if rows
                                       else None, stop_reason=reason, **ledger.sources.get(name, {}))
                if after_r1 and name == "network":
                    execution[name]["prior_wall_seconds"] = prior["network"]
                    execution[name]["remaining_budget_at_start"] = seconds
                write_json(prefix+"execution.json", execution)
                progress(f"{name} 已处理 {len(rows)}/{scope} 项设置，剩余 {scope-len(rows)}，截断原因 {reason}")
        write_json("summary.json", evidence.summarize(ledger.rows, execution))
        names = evidence.bundle_files(after_r1)
        write_json("manifest.json", dict(protocol_sha256=sha(SPEC),
                                         after_r1=after_r1,
                                         sha256={n: sha(guarded_path(OUT, n)) for n in names}))
    finally:
        keep_awake(0x80000000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run", "resume-after-r1", "verify"])
    parser.add_argument("--overall-deadline", help="ISO timestamp, including offset, of the eight-hour deadline")
    parser.add_argument("--work-dir", type=Path, help="worker directory parent (default: system temp/presolve_audit)")
    args = parser.parse_args()
    if args.command == "verify":
        print(json.dumps(evidence.verify(), indent=2, ensure_ascii=False))
    elif not args.overall_deadline:
        parser.error("run requires --overall-deadline")
    else:
        run(args.overall_deadline, after_r1=args.command == "resume-after-r1", work_dir=args.work_dir)


if __name__ == "__main__":
    main()
