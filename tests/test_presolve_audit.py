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

from presolve_audit import core, evidence, freight, network, run, tree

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

    def test_actual_freight_gap_on_either_side(self):
        on = core.side("optimal", 100, 99, "a", 100, mip_gap=0.0)
        off = core.side("optimal", 101, 99, "b", 101, mip_gap=1e-9)
        row = dict(layer="F1", on=on, off=off)
        self.assertEqual(core.classify(row), "false_optimum_off")
        for mode in ("on", "off"):
            amended = dict(row)
            amended[mode] = dict(row[mode], mip_gap=1.1e-9)
            self.assertEqual(core.classify(amended), "interval_agreement")
            amended["off"] = dict(amended["off"], dual_bound=100.5)
            self.assertEqual(core.classify(amended), "bound_contradiction")

    def test_limited_without_cross_check(self):
        empty = core.side("limited", None, None, None, None)
        optimal = core.side("optimal", 10, 10, [0], 10)
        for on, off in ((empty, optimal), (optimal, empty), (empty, empty)):
            self.assertEqual(core.classify(dict(layer="R1", on=on, off=off)), "uncheckable")

    def test_network_sparse_and_dense_plan_differences(self):
        a = dict(ship={"s": 2}, inv=np.array([[0.0, 0.0]]))
        b = dict(ship={"t": 3}, inv=np.array([[0.0, 1e-6]]))
        diffs = network.vector_differences(a, b)
        self.assertEqual(diffs, dict(ship=3, inv=1e-6))
        side = core.side("optimal", 10, 10, "a", 10)
        row = dict(layer="network", on=side, off=dict(side, action="b"), component_max_abs_diff=diffs)
        self.assertEqual(core.classify(row), "tie")
        diffs["ship"] = 0
        self.assertEqual(core.classify(row), "agree")

    def test_archived_yard_lower_bound_and_tight_gap(self):
        rows = list(tree.lines(core.OUT / "continuation_records.jsonl"))
        y = freight.yard(rows)
        self.assertTrue(y["contains_contradictory_bound"])
        self.assertEqual(y["off_contradictory_bound_ids"], ["fixed/other designs/border_congestion"])
        self.assertIsNone(y["off"][0])
        points = network.claims([r for r in rows if r["layer"] == "network"])
        self.assertEqual(len(points), 10)
        for claim in points:
            self.assertEqual("overlap" in claim, claim["gap"] == 0.001)
            for mode in ("on", "off"):
                low, high = claim[mode]["interval"]
                self.assertLessEqual(low, claim[mode]["point"])
                self.assertLessEqual(claim[mode]["point"], high)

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
            rows = [r for r in tree.lines(evidence.OUT / "continuation_records.jsonl") if r.get("group") == "C2"]
            for row in rows:
                run.append(out / "records.jsonl", row)
            (out / "calls.jsonl").touch()
            (out / "execution.json").write_text(json.dumps(execution))
            summary = evidence.summarize(rows, execution)
            (out / "summary.json").write_text(json.dumps(summary))
            files = ("records.jsonl", "calls.jsonl", "summary.json", "execution.json")
            manifest = dict(protocol_sha256=core.sha(core.SPEC), sha256={k: core.sha(out/k) for k in files})
            (out / "manifest.json").write_text(json.dumps(manifest))
            self.assertEqual(evidence.verify(out), summary)
            for key, invalid in (("contains_contradictory_bound", False), ("off_contradictory_bound_ids", [])):
                yard = summary["yard_fixed_interval"]
                original, yard[key] = yard[key], invalid
                (out / "summary.json").write_text(json.dumps(summary))
                manifest["sha256"]["summary.json"] = core.sha(out / "summary.json")
                (out / "manifest.json").write_text(json.dumps(manifest))
                with self.assertRaisesRegex(RuntimeError, "summary replay"):
                    evidence.verify(out)
                yard[key] = original


@unittest.skipUnless(PLANNING, "requires the optional planning extra")
class PlanningAuditTests(unittest.TestCase):
    def test_pulp_worker(self):
        for mode, calls in spawn(spawn_planning).items():
            self.assertEqual(len(calls), 3)
            expected = "choose" if mode == "on" else "off"
            self.assertTrue(all(c["pid"] != os.getpid() and c["presolve"] == expected for c in calls))
