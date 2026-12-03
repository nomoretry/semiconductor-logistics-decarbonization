"""NumPy categorical PPO for local critics or one centralized critic."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .environment import Float, Int, State, demand_path


@dataclass
class Moments:
    mean: Float
    variance: Float
    count: int = 0

    def transform(self, x: Float, update: bool) -> Float:
        if update:
            total = self.count + len(x)
            delta = x.mean(axis=0) - self.mean
            self.variance = (self.variance * self.count + x.var(axis=0) * len(x)
                             + delta**2 * self.count * len(x) / total) / total
            self.mean = self.mean + delta * len(x) / total
            self.count = total
        return np.asarray((x - self.mean) / np.sqrt(self.variance + 1e-8), dtype=np.float64)


class Network:
    def __init__(self, features: int, outputs: int, rng: np.random.Generator) -> None:
        self.params: list[Float] = []
        for n, m in ((features, 64), (64, 64), (64, outputs)):
            self.params.extend((rng.normal(0, 1 / np.sqrt(n), (n, m)), np.zeros(m)))
        self.m = [np.zeros_like(p) for p in self.params]
        self.v = [np.zeros_like(p) for p in self.params]
        self.step = 0

    def forward(self, x: Float) -> tuple[Float, Float, Float]:
        w, b, u, c, v, d = self.params
        first = np.tanh(x @ w + b)
        second = np.tanh(first @ u + c)
        return second @ v + d, first, second

    def update(self, x: Float, first: Float, second: Float, derivative: Float) -> None:
        d2 = (derivative @ self.params[4].T) * (1 - second**2)
        d1 = (d2 @ self.params[2].T) * (1 - first**2)
        grads = [x.T @ d1, d1.sum(axis=0), first.T @ d2, d2.sum(axis=0),
                 second.T @ derivative, derivative.sum(axis=0)]
        norm = np.sqrt(sum(float((g**2).sum()) for g in grads))
        self.step += 1
        for p, m, v, g in zip(self.params, self.m, self.v, grads, strict=True):
            grad = g * min(1.0, 0.5 / max(norm, 1e-12))
            m *= 0.9
            m += 0.1 * grad
            v *= 0.999
            v += 0.001 * grad**2
            p -= 3e-4 * (m / (1 - 0.9**self.step)) / (np.sqrt(v / (1 - 0.999**self.step)) + 1e-8)


def probabilities(logits: Float) -> Float:
    scaled = np.exp(logits - logits.max(axis=1, keepdims=True))
    return np.asarray(scaled / scaled.sum(axis=1, keepdims=True), dtype=np.float64)


class Learner:
    def __init__(self, shared: bool, seed: int) -> None:
        self.shared = shared
        self.rng = np.random.default_rng(seed)
        size = State.initial().observations(shared).shape[-1]
        self.actors = [Network(size, 21, self.rng) for _ in range(3)]
        self.critics = [Network(size, 1, self.rng) for _ in range(1 if shared else 3)]
        self.stats = [Moments(np.zeros(size), np.ones(size)) for _ in range(3)]

    def features(self, state: State, update: bool) -> Float:
        raw = state.observations(self.shared)
        return np.stack([s.transform(raw[:, i], update) for i, s in enumerate(self.stats)], axis=1)

    def greedy(self, state: State) -> Int:
        x = self.features(state, False)
        return np.column_stack([net.forward(x[:, i])[0].argmax(axis=1) for i, net in enumerate(self.actors)])

    def rollout_update(self, episode_start: int, batch: int = 8, horizon: int = 200) -> float:
        demand = np.stack([demand_path(10000 + episode_start + e, horizon) for e in range(batch)])
        state = State.initial(batch)
        xs, actions, logps, rewards, values = [], [], [], [], []
        for t in range(horizon):
            state.receive_and_serve(demand[:, t])
            x = self.features(state, True)
            probs = np.stack([probabilities(net.forward(x[:, i])[0]) for i, net in enumerate(self.actors)], axis=1)
            draws = self.rng.random((batch, 3, 1))
            orders = np.minimum((draws > probs.cumsum(axis=2)).sum(axis=2), 20)
            xs.append(x)
            actions.append(orders)
            logps.append(np.log(np.take_along_axis(probs, orders[:, :, None], axis=2)[:, :, 0]))
            values.append(np.column_stack([net.forward(x[:, i])[0] for i, net in enumerate(self.critics)]))
            state.place(orders)
            rewards.append(-state.cost() / 20)
        v = np.stack(values)
        r = np.stack(rewards)
        advantages = np.zeros_like(v)
        carry = np.zeros_like(v[0])
        following = np.zeros_like(v[0])
        for t in reversed(range(horizon)):
            carry = r[t, :, None] + 0.99 * following - v[t] + 0.99 * 0.95 * carry
            advantages[t] = carry
            following = v[t]
        count = horizon * batch
        obs = np.stack(xs).reshape(count, 3, -1)
        act = np.stack(actions).reshape(count, 3)
        old = np.stack(logps).reshape(count, 3)
        adv = advantages.reshape(count, -1)
        returns = (advantages + v).reshape(count, -1)
        adv = (adv - adv.mean(axis=0)) / (adv.std(axis=0) + 1e-8)
        for _ in range(4):
            permutation = self.rng.permutation(count)
            for start in range(0, count, 400):
                idx = permutation[start:start + 400]
                rows = np.arange(len(idx))
                for i, net in enumerate(self.actors):
                    x = obs[idx, i]
                    logits, h1, h2 = net.forward(x)
                    prob = probabilities(logits)
                    logp = np.log(np.maximum(prob, 1e-300))
                    selected = act[idx, i]
                    ratio = np.exp(logp[rows, selected] - old[idx, i])
                    a = adv[idx, 0 if self.shared else i]
                    active = np.where(a >= 0, ratio <= 1.2, ratio >= 0.8)
                    weight = -ratio * a * active / len(idx)
                    gradient = -weight[:, None] * prob
                    gradient[rows, selected] += weight
                    entropy = -(prob * logp).sum(axis=1, keepdims=True)
                    gradient += 0.01 * prob * (logp + entropy) / len(idx)
                    net.update(x, h1, h2, gradient)
                for i, net in enumerate(self.critics):
                    x = obs[idx, i]
                    prediction, h1, h2 = net.forward(x)
                    net.update(x, h1, h2, (prediction - returns[idx, i, None]) / len(idx))
        return float(-20 * r.sum(axis=0).mean())
