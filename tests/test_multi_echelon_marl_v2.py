"""Registered numerical checks for the repaired multi-agent inventory learners."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from multi_echelon_rl.environment import State
from multi_echelon_rl.learning import Network, probabilities
from multi_echelon_rl.learning_v2 import METHODS, Batch, Policy, PopArt, gae, sequential
from multi_echelon_rl.training_v2 import restore, save


class LearningTests(unittest.TestCase):
    def test_popart_preserves_raw_output(self) -> None:
        rng = np.random.default_rng(42)
        net = Network(8, 1, rng)
        x = rng.normal(size=(87, 8))
        scale = PopArt()
        for target in (np.full(87, -421.0), rng.normal(-350, 50, 87)):
            before = scale.sigma * net.forward(x)[0] + scale.mu
            scale.adapt(target, net, 0.01)
            after = scale.sigma * net.forward(x)[0] + scale.mu
            self.assertLess(float(np.max(np.abs(after - before))), 1e-10)
            if np.ptp(target) == 0:
                self.assertEqual(scale.sigma, 0.01)

    def test_bootstrap(self) -> None:
        v = np.zeros((200, 1, 1))
        v[-1] = 123
        r = np.zeros((200, 1))
        r[-2:] = [[-2], [-999]]
        a = gae(r, v)
        self.assertEqual(a.shape, (199, 1, 1))
        self.assertAlmostEqual(a[-1, 0, 0], -2 + 0.99 * 123)
        self.assertAlmostEqual(a[-2, 0, 0], 0.99 * 0.95 * a[-1, 0, 0])

    def test_sequential_full_batch_ratio(self) -> None:
        rng = np.random.default_rng(3)
        size = 1600
        actors = [Network(8, 3, rng) for _ in range(2)]
        x = rng.normal(size=(size, 2, 8))
        actions = np.zeros((size, 2), dtype=np.int64)
        old = np.column_stack([np.log(probabilities(a.forward(x[:, i])[0])[:, 0]) for i, a in enumerate(actors)])
        adv = np.ones((size, 1))
        batch = Batch(x, x, actions, old, adv, adv, np.zeros(1), np.zeros(2))
        factors = sequential(actors, batch, np.array([1, 0]), rng)
        ratio = probabilities(actors[1].forward(x[:, 1])[0])[:, 0] / np.exp(old[:, 1])
        np.testing.assert_array_equal(factors[0], np.ones(size))
        np.testing.assert_allclose(factors[1], ratio, rtol=1e-12)
        self.assertGreater(float(factors[1].max()), 1.2)
        second = probabilities(actors[0].forward(x[:, 0])[0])[:, 0] / np.exp(old[:, 0])
        np.testing.assert_allclose(factors[2], ratio * second, rtol=1e-12)

    def test_two_episode_updates_and_restore(self) -> None:
        dimensions = ((8, 8, 3), (8, 28, 1), (28, 8, 3), (28, 28, 1), (8, 28, 1))
        for method, (actor_width, critic_width, critics) in zip(METHODS, dimensions, strict=True):
            with self.subTest(method=method):
                policy = Policy(method, 5)
                batch = policy.collect(0, 2)
                self.assertEqual(batch.actor.shape, (398, 3, actor_width))
                self.assertEqual(batch.critic.shape, (398, critics, critic_width))
                prior = [n.params[4].copy() for n in policy.actors + policy.critics]
                trace = policy.update(batch)
                self.assertEqual(bool(trace), method == "happo")
                for before, net in zip(prior, policy.actors + policy.critics, strict=True):
                    self.assertTrue(np.all(np.isfinite(net.params[4])))
                    self.assertFalse(np.array_equal(before, net.params[4]))
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "policy.npz"
                    save(path, policy, 400)
                    copy = restore(path)
                    for left, right in zip(copy.predict(State.initial(), False),
                                           policy.predict(State.initial(), False), strict=True):
                        np.testing.assert_array_equal(left, right)
