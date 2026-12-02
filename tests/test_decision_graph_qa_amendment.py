"""Exercise amendment scoring, offline dispatch boundaries and fixed-dispatch diagnostics."""
from __future__ import annotations

import argparse
import ast
import copy
import io
import json
import unittest
from collections import Counter
from contextlib import ExitStack, redirect_stdout
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from decision_graph_qa import llm_eval
from decision_graph_qa.consequence import Consequences, ContinuationFailure
from decision_graph_qa.llm import misread_v3, score_v3
from decision_graph_qa.llm.amendment_v3 import PILOT_CLUES, clues
from decision_graph_qa.llm.data import (
    PROTOCOLS,
    LlmError,
    append_jsonl,
    digest,
    load_config,
    plan,
    read_jsonl,
    response_path,
    results_root,
    verified_manifest,
    verify_file,
)
from decision_graph_qa.llm.score import _replay
from decision_graph_qa.llm.statement_check import load_graphs
from decision_graph_qa.llm.transport import Ledger
from decision_graph_qa.planner import AuditFailure, PlannerMismatch, SolveFailure

RATES = ["--input-usd-per-m", "2", "--cached-input-usd-per-m", "0.1",
         "--cache-write-usd-per-m", "2.5", "--output-usd-per-m", "10"]


class ReachedTransport(Exception):
    pass


def dispatch(*argv):
    parser = argparse.ArgumentParser()
    llm_eval.register(parser.add_subparsers(dest="command", required=True))
    with redirect_stdout(io.StringIO()):
        llm_eval.dispatch(parser.parse_args(argv))


class DispatchTests(unittest.TestCase):
    def test_denials_precede_senders_and_budgeted_pilot_reaches_stub(self):
        with ExitStack() as stack, TemporaryDirectory() as tmp:
            senders = [stack.enter_context(patch(name, side_effect=ReachedTransport)) for name in (
                "decision_graph_qa.llm.transport.Client.from_env", "decision_graph_qa.llm.batch.export_batches",
                "decision_graph_qa.llm.batch.submit_batch", "decision_graph_qa.llm.batch.fetch_batches",
                "decision_graph_qa.llm.batch.import_batches", "decision_graph_qa.llm.live.run")]
            root = ["--protocol", "v3", "--root", tmp]
            for args in (["llm-batch", "export", *root, "--pilot-root", tmp, "--phase", "main", "--arm", "S", *RATES],
                         ["llm-batch", "submit", *root, "--file", "unused", "--max-usd", "6", *RATES],
                         ["llm-batch", "fetch", *root], ["llm-batch", "import", *root, "unused", *RATES],
                         ["llm-run", *root, "--check", "--arm", "S"],
                         ["llm-run", *root, "--phase", "main", "--arm", "S", "--max-usd", "6", *RATES],
                         ["llm-run", *root, "--phase", "pilot", "--arm", "A", "--max-usd", "6", *RATES],
                         ["llm-score", *root, "--phase", "main", "--arm", "S"]):
                with self.subTest(args=args), self.assertRaises(LlmError):
                    dispatch(*args)
            pilot = ["llm-run", *root, "--phase", "pilot", "--arm", "S", *RATES]
            with self.assertRaisesRegex(LlmError, "--max-usd is required"):
                dispatch(*pilot)
            for sender in senders:
                sender.assert_not_called()
            live = senders[-1]
            live.side_effect = None
            live.return_value = {"stub": True}
            dispatch(*pilot, "--workers", "4", "--max-usd", "6")
            live.assert_called_once()
            self.assertEqual(len(live.call_args.args[1]), 96)
            self.assertEqual((live.call_args.kwargs["max_usd"], live.call_args.kwargs["workers"]), (Decimal(6), 4))
            senders[0].assert_not_called()

    def test_schema_sibling_and_replay_overrides(self):
        with TemporaryDirectory() as tmp, patch.dict(PROTOCOLS, {
            "v3.1": replace(PROTOCOLS["v3"], version="v3.1", root=Path(tmp))}):
            for old in ("v1", "v2"):
                with self.assertRaises(LlmError):
                    results_root("v3.1", PROTOCOLS[old].root/"pilot_S")
            for flag in ("--prompts", "--check"):
                with self.assertRaisesRegex(LlmError, "custom"):
                    dispatch("llm-prompts", "replay", "--protocol", "v3", flag, tmp)


class ScoringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = load_config("v3")
        cls.tasks = plan(cls.cfg, "pilot", "S")[:12]
        cls.graphs = load_graphs(cls.cfg)
        directory, files = verified_manifest(cls.cfg, "ablation")
        cls.cases = {(r["id"], r["arm"]): r for r in read_jsonl(verify_file(directory, files, "cases.jsonl.gz"))}
        cls.first = "test-stable-5171/mpc_scenarios/0"

    def test_clues_and_reader_boundary(self):
        four = PILOT_CLUES | {"test-upshift-5179/base_stock/3"}
        markers = {g["id"]: clues(g["observation"]) for g in self.graphs if g["id"] in four}
        self.assertEqual({key for key, r in markers.items() if r["clue"]}, PILOT_CLUES)
        positive = markers["test-stable-5227/mpc_scenarios/3"]
        self.assertEqual((positive["lo"], positive["hi"], positive["true_next_kg"]), (8, 8, 8))
        zero = markers["test-upshift-5179/base_stock/3"]
        self.assertEqual((zero["lo"], zero["hi"]), (0, 0))
        self.assertEqual(sum(r["initial"] for r in markers.values()), 2)
        tree = ast.parse(Path(misread_v3.__file__).read_text(encoding="utf-8"))
        imports = {key for node in ast.walk(tree) for key in
                   ([a.name for a in node.names] if isinstance(node, ast.Import)
                    else [node.module] if isinstance(node, ast.ImportFrom) else [])}
        self.assertLessEqual(imports, {"__future__", "numpy", "scipy.optimize", "scipy.sparse", "reader_v3",
                                       "rules_v3", "rules", "json", "re", "fractions", "typing", "dataclasses"})

    def test_error_classes_and_real_effects(self):
        graph, env = next(_replay(self.graphs, {self.first}))
        counts = Counter()
        compare = Consequences(env, graph, counts)
        one, five = (self.cases[self.first, arm] for arm in ("I1", "I5"))
        another = next(a for a in one["ties"] if a != one["planner"])

        def judge(arm, action=None, status="ok"):
            reply = None if status == "missing" else {"status": status, "parsed": action}
            return score_v3.evaluate(graph, arm, self.cases[self.first, arm], reply, compare, counts)

        for arm, action, status, expected, violation, missing_delta in (
            ("I1", another, "ok", "other_tie", False, False),
            ("I1", [[0, 0]]*3, "ok", "suboptimal", False, False),
            ("I5", five["gold"], "ok", "stated_infeasible", False, False),
            ("I5", [[-1]], "ok", "true_violation", True, True),
            ("I5", None, "missing", "missing", None, True),
            ("I5", None, "parse_failure", "parse_failure", None, True),
        ):
            with self.subTest(expected=expected):
                row = judge(arm, action, status)
                self.assertEqual((row["classification"], row["violation"]), (expected, violation))
                self.assertEqual(all(v is None for v in row["delta"].values()), missing_delta)
        with patch.object(compare, "compare", side_effect=ContinuationFailure("continuation test", {})):
            row = judge("I5", five["planner"])
            self.assertEqual((row["classification"], row["error"]["type"]), ("offline_error", "ContinuationFailure"))
        with patch.object(score_v3, "grade_graph", side_effect=SolveFailure("ordinary")):
            self.assertEqual(judge("I5", five["planner"])["error"]["type"], "SolveFailure")
        for exc in (AuditFailure("audit"), PlannerMismatch("mismatch"), LlmError("contradiction")):
            with patch.object(score_v3, "fixed_cost", side_effect=exc), self.assertRaises(type(exc)):
                judge("I5", five["gold"])

    def test_rostered_calls_and_manual_gate(self):
        cfg = self.cfg
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            journal = Ledger(root)
            for index, task in enumerate(self.tasks):
                fields = {"task_key": task.custom_id, "phase": "pilot", "request_hash": task.request_hash}
                if index == 0:
                    journal.reserve("timeout", Decimal(".643"), fields)
                    journal.settle("timeout", Decimal(".643"), {**fields, "service_tier": None})
                    append_jsonl(response_path(root, "pilot", "S"), {**fields, "custom_id": task.custom_id,
                                 "arm": "S", "status": "error"})
                journal.reserve(str(index), Decimal(".643"), fields)
                journal.settle(str(index), Decimal(".05"), {**fields, "service_tier": "default"})
                action = self.cases[task.graph, task.context]["planner"]
                append_jsonl(response_path(root, "pilot", "S"), {**fields, "custom_id": task.custom_id, "arm": "S",
                             "status": "ok", "parsed": action, "charged_usd": "0.05", "seconds": 1.0,
                             "model": "offline", "usage": None})
            with patch.object(score_v3, "plan", side_effect=lambda c,*a: self.tasks if c["schema_version"] == 3
                              else plan(c,*a)):
                result = score_v3.score_pilot(root, cfg, "pilot", "S", "full")
            self.assertEqual((result["expected"], result["terminal"], result["complete"], result["offline_errors"]),
                             (12, 12, True, 0))
            arm = result["arms"][self.tasks[0].context]["model"]
            self.assertEqual((arm["calls"], arm["per_call_cost_usd"]["max"]), (5, .643))
            self.assertEqual(sum(a["model"]["calls"] for a in result["arms"].values()), 13)
            self.assertEqual(sum(Decimal(a["model"]["per_call_cost_usd"]["total"]) for a in result["arms"].values()),
                             Decimal("1.243"))
            self.assertEqual(result["stage_gate"], {"terminal": 12, "truncated_plus_parse_failures": 0,
                             "service_tiers": {"None": 1, "default": 12}, "settled_plus_reserved_usd": "1.243",
                             "automatic_pass": True, "manual_review": "pending"})
            out = root/"pilot_S"
            files = json.loads((out/"manifest_pilot_S.json").read_bytes())["files"]
            self.assertEqual(set(files), {"scores_pilot_S.jsonl.gz", "summary_pilot_S.json"})
            self.assertTrue(all(digest(out/name) == value for name, value in files.items()))
            with patch.object(score_v3, "plan", side_effect=lambda c,*a: self.tasks if c["schema_version"] == 3
                              else plan(c,*a)), patch.object(Consequences, "compare",
                              side_effect=ContinuationFailure("offline smoke", {})):
                partial = score_v3.score_pilot(root, cfg, "pilot", "S", "full")
            self.assertEqual((partial["terminal"], partial["complete"], partial["status"]), (12, False, "partial"))
            self.assertGreaterEqual(partial["offline_errors"], 12)
            broken = copy.deepcopy(cfg)
            broken["seeds"]["bootstrap"] += 1
            with self.assertRaisesRegex(LlmError, "Bootstrap"):
                score_v3.score_pilot(root, broken, "pilot", "S", "full")
