"""Check the registered scope, the statement-only reader and cumulative exclusion cuts."""
from __future__ import annotations

import ast
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from decision_graph_qa.llm import reader_v3
from decision_graph_qa.llm.ablation_optima import combine, models, optimum, ties
from decision_graph_qa.llm.data import PROTOCOLS, LlmError, load_config, plan, read_jsonl, response_path, results_root
from decision_graph_qa.llm.info_removal_check import text_checks
from decision_graph_qa.llm.live import run
from decision_graph_qa.llm.score_v3 import pilot_references
from decision_graph_qa.llm.statement import statement as full_statement
from decision_graph_qa.llm.statement_check import load_graphs
from decision_graph_qa.llm.statement_v3 import ARMS, statement
from tests.test_decision_graph_qa_llm_live import PRICES, fake_server, reply


class InformationRemovalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = load_graphs(load_config("v2"))[0]

    def test_reader_import_boundary(self):
        tree = ast.parse(Path(reader_v3.__file__).read_text(encoding="utf-8"))
        imported = {path for node in ast.walk(tree) for path in
                    ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                     else [node.module] if isinstance(node, ast.ImportFrom) else [])}
        self.assertLessEqual(imported, {"__future__", "dataclasses", "fractions", "json", "re", "typing",
                                        "numpy", "scipy.optimize", "scipy.sparse", "rules_v3"})

    def test_only_registered_lines_change_and_allocation_is_read_from_text(self):
        graph = self.graph
        for arm in ARMS:
            text_checks(graph, arm, statement(graph, arm), full_statement(graph, "B", "None"))
        text = statement(graph, "I5")
        lines = [line.partition(" = ")[0] + " = [[0,0],[0,0],[0,0]]" if " (capacity_by_sku) = " in line else line
                 for line in text.splitlines()]
        problem = reader_v3.parse("\n".join(lines))
        dispatch, value = reader_v3.optimize(problem)
        self.assertFalse(any(q for period in dispatch for sku in period for q in sku))
        self.assertAlmostEqual(value, float(reader_v3.exact_cost(problem, dispatch)))

    def test_enumerated_sku_combinations_contain_the_reference(self):
        problems = models(self.graph["observation"], "I5")
        plans = [optimum(m) for m in problems]
        found = ties(problems, plans)
        self.assertIn(combine(plans)[0], found)
        self.assertEqual(len(found), len({str(action) for action in found}))

    def test_phase_and_result_isolation_before_reading_any_prompts(self):
        for phase in ("main", "smoke", "p3"):
            with self.assertRaisesRegex(LlmError, "pilot S"):
                plan({"schema_version": 3}, phase, "S")
        with self.assertRaisesRegex(LlmError, "pilot S"):
            plan({"schema_version": 3}, "pilot", "A")
        for version in ("v1", "v2"):
            for owner, foreign in ((version, "v3"), ("v3", version)):
                for path in (PROTOCOLS[foreign].root, PROTOCOLS[foreign].root / "pilot_S"):
                    with self.assertRaises(LlmError):
                        results_root(owner, path)


class FrozenPilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config("v3")
        cls.tasks = plan(cls.config, "pilot", "S")

    def test_request_hashes_scope_and_order(self):
        old = plan(load_config("v2"), "pilot", "S")
        hashes = {row["custom_id"]: row["request_hash"] for row in
                  read_jsonl(response_path(PROTOCOLS["v2"].root, "pilot", "S"))}
        self.assertEqual(hashes, {task.custom_id: task.request_hash for task in old})
        self.assertEqual(len(pilot_references(self.config["sources"])), 32)
        self.assertEqual(len(self.tasks), 96)
        self.assertEqual(len({t.custom_id for t in self.tasks}), 96)
        for before, after in zip(old, self.tasks, strict=True):
            self.assertEqual(before.graph, after.graph)
            self.assertEqual(before.body, {**after.body, "input": before.body["input"]})
        for index in range(0, 96, 3):
            self.assertEqual({t.context for t in self.tasks[index:index+3]}, set(ARMS))
        for phase in ("smoke", "main", "p3"):
            with self.assertRaises(LlmError):
                plan(self.config, phase, "S")

    def test_registered_tasks_on_loopback(self):
        def respond(index, body):
            tier = "priority" if index == 2 else "default"
            return 200, {**reply(), "service_tier": tier}, None, 0

        with TemporaryDirectory() as temp, fake_server(respond) as arrivals:
            root = Path(temp)
            first = run(root, self.tasks, PRICES, workers=1, max_usd=Decimal("6"), max_calls=1, config=self.config)
            self.assertEqual((first["attempted"], first["stop_reason"]), (1, "max_calls"))
            capped = run(root, self.tasks, PRICES, workers=1, max_usd=Decimal("0.10"), config=self.config)
            self.assertEqual((capped["attempted"], capped["stop_reason"]), (0, "max_usd"))
            tier = run(root, self.tasks, PRICES, workers=1, max_usd=Decimal("6"), config=self.config)
            self.assertEqual((tier["attempted"], tier["stop_reason"]), (2, "service_tier"))
            self.assertEqual([body for _, body, _ in arrivals], [task.body for task in self.tasks[:3]])
            events = list(read_jsonl(root / "ledger.jsonl"))
            self.assertEqual([r["event"] for r in events], ["reserve", "settle"] * 3)
            for reserve, settle in zip(events[::2], events[1::2], strict=True):
                self.assertEqual(reserve["attempt_id"], settle["attempt_id"])
                self.assertEqual(reserve["request_hash"], settle["request_hash"])
