"""Presolve switch and evidence checks on small independent models."""
import importlib.util
import json
import multiprocessing
import os
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import numpy as np

from presolve_audit import core, evidence, run, tree

PLANNING = all(importlib.util.find_spec(n) for n in ("pulp", "highspy"))


def spawn_tree():
    from rolling_inventory import planning as inventory
    from rolling_tree import planning
    from tests.test_rolling_tree import RULE, small_state

    obs = small_state([4, 4], 20)
    demand = np.asarray([obs["forecast"][:2]], dtype=float)
    model = planning.Model(obs, demand, 0)
    result = {}
    for mode in ("on", "off"):
        capture = core.Capture(mode)
        with capture.scipy():
            sol, _ = planning.solve(model, 30)
            planning.tie_robust(model, model, sol["value"], RULE, 30)
            planning.solve_fixed_first(model, sol["action"], 30)
            inventory.solve(obs, demand)
        result[mode] = capture.calls
    with patch.object(model, "replay", side_effect=ValueError("MILP_objective_replay")):
        row, _ = tree.solve_side({"id": "test", "obs": obs, "purpose": "M1"}, "off", (model, None))
    return result, row


def spawn_planning():
    from electric_freight import fleet
    from network_planning.model import solve
    from tests.test_fleet import SMALL
    from tests.test_network_planning import NetworkPlanningTests

    net = NetworkPlanningTests().tiny()
    cfg = fleet.load_v2(SMALL)
    sc = fleet.make_scenario(cfg, "small", 1.0, with_chips=False)
    result = {}
    for mode in ("on", "off"):
        network = core.Capture(mode)
        with network.pulp(network=True):
            solve(net, duals=True)
        cargo = core.Capture(mode)
        opts = {"highs_options": {"presolve": "off"}} if mode == "off" else {}
        with cargo.pulp():
            fleet.solve(cfg, [sc], mode="diesel", time_limit=30, **opts)
        result[mode] = network.calls + cargo.calls
    return result


def spawn(fn):
    with ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn")) as pool:
        return pool.submit(fn).result()


class AuditTests(unittest.TestCase):
    def test_continuation_drain_leaves_checkpoint_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, scratch = Path(tmp) / "audit", Path(tmp) / "scratch"
            out.mkdir()
            scratch.mkdir()
            before = b'{"previous":true}\n'
            for name in ("records.jsonl", "calls.jsonl", "execution.json"):
                (out / name).write_bytes(before)
            row = dict(kind="comparison", layer="network", id="test", incomparable="missing plan")
            run.append(scratch / "rows-1.jsonl", row)
            run.append(scratch / "calls-1.jsonl", {"side": "on", "presolve": "choose"})
            ledger = run.Ledger(scratch, "continuation_")
            with patch.object(core, "OUT", out), patch.object(run, "OUT", out):
                ledger.drain()
                ledger.drain()
            self.assertEqual(list(tree.lines(out / "continuation_records.jsonl")), [row])
            self.assertEqual(len(list(tree.lines(out / "continuation_calls.jsonl"))), 1)
            for name in ("records.jsonl", "calls.jsonl", "execution.json"):
                self.assertEqual((out / name).read_bytes(), before)

    def test_strict_network_pair_write_and_read(self):
        on = core.side("optimal", 100, 99, "first", 100, kpis={"emissions_t": np.float32(2.5)})
        off = dict(on, action="second", kpis={"emissions_t": np.float64(2.5)})
        row = dict(id="marvell/frontier/base", layer="network", gap=0.001, interval=True, on=on, off=off,
                   archive_checks={"emissions_t": on["kpis"]["emissions_t"] == 2.5}, count=np.int64(2))
        with tempfile.TemporaryDirectory() as tmp, patch.object(run, "SCRATCH", Path(tmp)):
            run.emit(row)
            path = next(Path(tmp).glob("rows-*.jsonl"))
            stored, = tree.lines(path)
            self.assertEqual(stored, dict(kind="comparison", **row))
            self.assertIs(type(stored["archive_checks"]["emissions_t"]), bool)
            self.assertIs(type(stored["count"]), int)
            self.assertIs(type(stored["on"]["kpis"]["emissions_t"]), float)
            self.assertEqual(core.classify(stored), "tie")
            for value in (np.float32(np.nan), np.float64(np.inf)):
                with self.assertRaises(ValueError):
                    run.emit(dict(row, invalid=value))
            with self.assertRaises(TypeError):
                run.emit(dict(row, invalid=object()))
            self.assertEqual(len(list(tree.lines(path))), 1)

    def test_scipy_worker(self):
        result, error = spawn(spawn_tree)
        for mode, calls in result.items():
            self.assertEqual(len(calls), 4)
            self.assertTrue(all(c["pid"] != os.getpid() and c["options"]["presolve"] is (mode == "on") for c in calls))
        self.assertEqual(error["error"], "MILP_objective_replay")
        self.assertIsNone(error["replayed_objective"])

    def test_comparisons(self):
        a = core.side("optimal", 10, 10, [0], 10)
        row = dict(id="test", layer="R1", on=a, off=dict(a, action=[1]))
        self.assertEqual(core.classify(row), "tie")
        row["off"] = core.side("limited", 12, 9.0, None, 12)
        self.assertEqual(core.classify(row), "time_limited")
        row["off"] = core.side("limited", 9, 8, None, 9)
        self.assertEqual(core.classify(row), "false_optimum_on")
        row["off"] = core.side("infeasible", None, None, None, None)
        self.assertEqual(core.classify(row), "false_infeasible_off")
        row["on"] = core.side("limited", 12, 9, None, 12)
        row["off"] = core.side("limited", 15, 13, None, 15)
        self.assertEqual(core.classify(row), "bound_contradiction")
        self.assertEqual(core.classify(dict(row, incomparable="dependent input")), "incomparable")
        row.update(on=core.side("optimal", 13, 9, None, 13), off=core.side("optimal", 12, 10, None, 12), interval=True)
        self.assertEqual(core.classify(row), "interval_agreement")

    def test_output_scope_and_summary_tampering(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(core, "OUT", Path(tmp) / "audit"):
            out = core.OUT
            out.mkdir()
            for existing in ("rolling_tree_closing", "network_planning", "electric_freight_v2"):
                with self.assertRaises(ValueError):
                    core.guarded_path(core.ROOT / "benchmark_results" / existing, "runs.jsonl")
            with self.assertRaises(ValueError):
                core.guarded_path(out, "../runs.jsonl")
            execution = dict(R1={}, network={}, F1={})
            rows = []
            for name in ("records.jsonl", "calls.jsonl"):
                core.guarded_path(out, name).touch()
            (out / "execution.json").write_text(json.dumps(execution))
            summary = evidence.summarize(rows, execution)
            (out / "summary.json").write_text(json.dumps(summary))
            files = ("records.jsonl", "calls.jsonl", "summary.json", "execution.json")
            manifest = dict(protocol_sha256=core.sha(core.SPEC), sha256={k: core.sha(out/k) for k in files})
            (out / "manifest.json").write_text(json.dumps(manifest))
            self.assertEqual(evidence.verify(out), summary)
            summary["layers"]["R1"]["objects"] = 1
            (out / "summary.json").write_text(json.dumps(summary))
            manifest["sha256"]["summary.json"] = core.sha(out / "summary.json")
            (out / "manifest.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(RuntimeError, "summary replay"):
                evidence.verify(out)


@unittest.skipUnless(PLANNING, "requires the optional planning extra")
class PlanningAuditTests(unittest.TestCase):
    def test_pulp_worker(self):
        for mode, calls in spawn(spawn_planning).items():
            self.assertEqual(len(calls), 3)
            expected = "choose" if mode == "on" else "off"
            self.assertTrue(all(c["pid"] != os.getpid() and c["presolve"] == expected for c in calls))
