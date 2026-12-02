"""Check the registered scope, the statement-only reader and cumulative exclusion cuts."""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

from decision_graph_qa.llm import reader_v3
from decision_graph_qa.llm.ablation_optima import combine, models, optimum, ties
from decision_graph_qa.llm.data import PROTOCOLS, LlmError, load_config, plan, results_root
from decision_graph_qa.llm.info_removal_check import text_checks
from decision_graph_qa.llm.statement import statement as full_statement
from decision_graph_qa.llm.statement_check import load_graphs
from decision_graph_qa.llm.statement_v3 import ARMS, statement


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
