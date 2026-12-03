import unittest

import numpy as np

from multi_echelon_rl.environment import rule
from multi_echelon_rl.final_evaluation import evaluate_paths
from multi_echelon_rl.final_summary import LEARNED, RULES, path_record, summarize
from multi_echelon_rl.replay import physical_replay


class FinalEvaluationTests(unittest.TestCase):
    def test_calendar_replays_every_path_metric(self) -> None:
        demand = np.stack([np.tile([0, 10, 20], 10), np.tile([5, 15, 7], 10)])
        orders, record = evaluate_paths(demand, lambda state, _t: rule(state, np.array([43, 79, 115]), True))
        stock, owed, sent = physical_replay(demand, orders)
        self.assertEqual(record, path_record(demand, orders, stock, owed, sent))

    def test_bootstrap_preserves_pairing_and_independent_training_seeds(self) -> None:
        demand = np.stack([np.arange(30) % 17, np.arange(30) % 13, np.arange(30) % 11])
        _, base = evaluate_paths(demand, lambda state, _t: rule(state, np.array([43, 47, 48]), False))
        costs = np.asarray(base["cost"])
        records = {name: [dict(base, cost=(costs + offset).tolist())] for offset, name in enumerate(RULES)}
        for name in LEARNED:
            records[name] = [dict(base, cost=(costs + 100 * i).tolist()) for i in range(10)]
        result = summarize(records, np.ones(3), "echelon")
        # A constant paired shift has no path sampling uncertainty.
        np.testing.assert_allclose(result["differences"]["echelon_minus_installation"], [1, 1, 1])
        mean, low, high = result["differences"]["mappo_minus_ippo"]
        self.assertEqual(mean, 0)
        self.assertLess(low, 0)
        self.assertGreater(high, 0)
        self.assertAlmostEqual(result["methods"]["ippo"]["seed_sd"], np.std(100 * np.arange(10), ddof=1))
