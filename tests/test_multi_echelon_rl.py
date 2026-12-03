import unittest

import numpy as np

from multi_echelon_rl.environment import State, demand_path, rule
from multi_echelon_rl.evaluation import simulate
from multi_echelon_rl.learning import Learner
from multi_echelon_rl.optimization import build, hindsight, mpc
from multi_echelon_rl.replay import verify
from multi_echelon_rl.tuning import totals


class SerialInventoryTests(unittest.TestCase):
    def test_five_period_ledger(self) -> None:
        state = State.initial(lead=2)
        orders = [(20, 0, 0), (20, 20, 0), (20, 20, 0), (0, 20, 20), (0, 0, 0)]
        arrivals = [(10, 10, 10), (10, 10, 10), (20, 0, 0), (10, 20, 0), (20, 10, 0)]
        ships = [(20, 10, 10), (20, 20, 0), (20, 10, 20), (10, 20, 10), (10, 10, 0)]
        stock = [(10, 20, 20), (0, 10, 30), (0, 0, 10), (0, 0, 0), (10, 0, 0)]
        backlog = [(0, 0, 0), (0, 0, 0), (0, 10, 0), (10, 10, 10), (0, 0, 30)]
        for t, demand in enumerate((20, 20, 20, 20, 0)):
            received, sent = state.receive_and_serve(np.array([demand]))
            np.testing.assert_array_equal(received[0], arrivals[t])
            np.testing.assert_array_equal(sent[0], ships[t])
            np.testing.assert_array_equal(state.stock[0], stock[t])
            np.testing.assert_array_equal(state.backlog[0], backlog[t])
            np.testing.assert_array_equal(state.position(False).cumsum(axis=1), state.position(True))
            state.place(np.array([orders[t]]))
            np.testing.assert_array_equal(state.previous[0], orders[t])

    def test_initial_positions_and_simultaneous_order_counterexample(self) -> None:
        state = State.initial()
        # Prior to processing, the two announced internal orders are still outstanding.
        np.testing.assert_array_equal(state.position(False), [[50, 50, 60]])
        np.testing.assert_array_equal(state.position(True), [[50, 100, 160]])
        np.testing.assert_array_equal(state.previous[0, :2], [10, 10])
        state.receive_and_serve(np.array([10]))
        np.testing.assert_array_equal(state.position(False), [[50, 50, 50]])
        np.testing.assert_array_equal(state.position(True), [[50, 100, 150]])
        np.testing.assert_array_equal(rule(state, np.array([55, 55, 55]), False), [[5, 5, 5]])
        np.testing.assert_array_equal(rule(state, np.array([55, 110, 165]), True), [[5, 10, 15]])

    def test_contemporaneous_orders_unconstrained_equivalence(self) -> None:
        # Alternative timing in this fixture alone. Each order debits the supplier's
        # local position before its decision. Transfers within its echelon cancel.
        s = np.array([55, 55, 55])
        local = np.array([50, 50, 50])
        echelon = local.cumsum()
        for demand in (2, 9, 3, 12, 4):
            local[0] -= demand
            echelon -= demand
            installation_orders = []
            echelon_orders = []
            for stage in range(3):
                order = s[stage] - local[stage]
                installation_orders.append(order)
                local[stage] += order
                if stage < 2:
                    local[stage + 1] -= order
                shared_order = s[:stage + 1].sum() - echelon[stage]
                echelon_orders.append(shared_order)
                echelon[stage] += shared_order
            np.testing.assert_array_equal(installation_orders, echelon_orders)
            np.testing.assert_array_equal(local.cumsum(), echelon)

    def test_tuning_cost_matches_physical_replay(self) -> None:
        paths = np.stack([demand_path(seed, 50) for seed in range(3)])
        for shared, target in ((False, [53, 65, 60]), (True, [44, 90, 160])):
            levels = np.array(target)
            costs, _ = simulate(paths, lambda state, _t, v=levels, e=shared: rule(state, v, e))
            self.assertEqual(int(totals(levels[None, :], paths, shared)[0]), costs.sum())

    def test_mpc_objective_matches_explicit_greedy_dispatch(self) -> None:
        state = State.initial(lead=2)
        futures = np.array([[20, 0, 20, 3], [0, 18, 8, 20]])
        for t in range(3):
            state.receive_and_serve(np.array([20]))
            exact, _ = build(state, futures, greedy_shipping=True)
            compact, _ = build(state, futures, greedy_shipping=False)
            self.assertAlmostEqual(exact.solve()[0], compact.solve()[0], places=6)
            state.place(np.array([[20, 10 * t, 0]]))

    def test_short_hindsight_against_rules_and_mpc(self) -> None:
        for path in (np.array([10, 20, 0]), np.array([10, 0, 20])):
            lower, lp = hindsight(path, lead=2)
            self.assertLessEqual(lp, lower + 1e-6)
            for shared in (False, True):
                cost, _ = simulate(path[None, :], lambda s, _t, e=shared: rule(s, np.array([55, 60, 70]), e), lead=2)
                self.assertGreaterEqual(cost[0], lower - 1e-6)
            length = len(path)
            cost, _ = simulate(path[None, :], lambda s, t, n=length: mpc(s, 1, t + 1, n - t), lead=2)
            self.assertGreaterEqual(cost[0], lower - 1e-6)

    def test_frozen_selection_replay(self) -> None:
        result = verify()
        self.assertTrue(result["verified"])
        self.assertEqual(result["policy_paths"], 200)
        self.assertFalse(result["gate_passed"])

    def test_two_episode_ppo_updates_and_frozen_evaluation(self) -> None:
        for shared in (False, True):
            learner = Learner(shared, 0)
            before = learner.actors[0].params[0].copy()
            self.assertTrue(np.isfinite(learner.rollout_update(0, batch=2, horizon=12)))
            self.assertFalse(np.array_equal(before, learner.actors[0].params[0]))
            state = State.initial()
            state.receive_and_serve(np.array([10]))
            count = learner.stats[0].count
            orders = learner.greedy(state)
            np.testing.assert_array_equal(orders, learner.greedy(state))
            self.assertEqual(learner.stats[0].count, count)
            for path in (np.array([10, 20, 0]), np.array([10, 0, 20])):
                lower, _ = hindsight(path)
                cost, _ = simulate(path[None, :], lambda s, _t, model=learner: model.greedy(s))
                self.assertGreaterEqual(cost[0], lower - 1e-6)
