"""Independent observation and value information in clipped multi-agent PPO."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

from .environment import Float, Int, State, demand_path
from .learning import Moments, Network, probabilities

METHODS = ("ll", "lc", "sl", "sc", "happo")


@dataclass
class PopArt:
    mu: float = 0.0
    nu: float = 1.0
    initialized: bool = False

    @property
    def sigma(self) -> float:
        return float(np.sqrt(max(self.nu - self.mu**2, 1e-4)))

    def adapt(self, target: Float, net: Network, beta: float) -> None:
        old_mu, old_sigma = self.mu, self.sigma
        rate = beta if self.initialized else 1.0
        self.mu += rate * (float(target.mean()) - self.mu)
        self.nu += rate * (float(np.mean(target**2)) - self.nu)
        self.initialized = True
        net.params[4] *= old_sigma / self.sigma
        net.params[5][:] = (old_sigma * net.params[5] + old_mu - self.mu) / self.sigma


def gae(rewards: Float, values: Float) -> Float:
    """The last decision state supplies a bootstrap value, never a transition."""
    adv = np.empty_like(values[:-1])
    carry = np.zeros_like(values[0])
    for t in reversed(range(len(adv))):
        carry = rewards[t, :, None] + 0.99 * values[t + 1] - values[t] + 0.99 * 0.95 * carry
        adv[t] = carry
    return adv


def explained(target: Float, value: Float) -> Float:
    return np.asarray(1.0 - (target - value).var(axis=0) / target.var(axis=0), dtype=float)


@dataclass
class Batch:
    actor: Float
    critic: Float
    actions: Int
    old: Float
    advantage: Float
    target: Float
    ev: Float
    entropy: Float


def minibatches(rng: np.random.Generator, size: int) -> Iterator[Int]:
    for _ in range(4):
        order = rng.permutation(size)
        for start in range(0, size, 400):
            yield order[start:start + 400]


def actor_step(net: Network, x: Float, actions: Int, old: Float, advantage: Float) -> None:
    logits, h1, h2 = net.forward(x)
    prob = probabilities(logits)
    logp = np.log(np.maximum(prob, 1e-300))
    rows = np.arange(len(x))
    ratio = np.exp(logp[rows, actions] - old)
    active = np.where(advantage >= 0, ratio <= 1.2, ratio >= 0.8)
    weight = -ratio * advantage * active / len(x)
    gradient = -weight[:, None] * prob
    gradient[rows, actions] += weight
    entropy = -(prob * logp).sum(axis=1, keepdims=True)
    gradient += 0.01 * prob * (logp + entropy) / len(x)
    net.update(x, h1, h2, gradient)


def sequential(actors: list[Network], batch: Batch, order: Int,
               rng: np.random.Generator) -> list[Float]:
    """Full-batch factors before the first actor and after each actor update."""
    factors = [np.ones(len(batch.old))]
    for i in order:
        x = batch.actor[:, i]
        selected = batch.actions[:, i]
        old = batch.old[:, i]
        weighted = factors[-1] * batch.advantage[:, 0]
        for idx in minibatches(rng, len(old)):
            actor_step(actors[i], x[idx], selected[idx], old[idx], weighted[idx])
        prob = probabilities(actors[i].forward(x)[0])
        logp = np.log(prob[np.arange(len(old)), selected])
        factors.append(factors[-1] * np.exp(logp - old))
    return factors


def moments(width: int, count: int) -> list[Moments]:
    return [Moments(np.zeros(width), np.ones(width)) for _ in range(count)]


class Policy:
    def __init__(self, method: str, seed: int, beta: float = 0.01,
                 critic_rate: float = 3e-4, output_scale: float = 1.0) -> None:
        if method not in METHODS:
            raise ValueError(f"unknown method {method}")
        self.method, self.seed = method, seed
        self.beta, self.critic_rate = beta, critic_rate
        self.rng = np.random.default_rng(seed)
        self.shared = method in ("sl", "sc")
        self.central = method in ("lc", "sc", "happo")
        aw, cw = 28 if self.shared else 8, 28 if self.central else 8
        self.actors = [Network(aw, 21, self.rng) for _ in range(3)]
        self.critics = [Network(cw, 1, self.rng) for _ in range(1 if self.central else 3)]
        for net in self.critics:
            net.params[4] *= output_scale
        self.actor_stats = moments(aw, 3)
        self.critic_stats = moments(cw, len(self.critics))
        self.scales = [PopArt() for _ in self.critics]

    def features(self, state: State, update: bool) -> tuple[Float, Float]:
        a = state.observations(self.shared)
        c = a if self.shared == self.central else state.observations(self.central)
        return (np.stack([s.transform(a[:, i], update) for i, s in enumerate(self.actor_stats)], axis=1),
                np.stack([s.transform(c[:, i], update) for i, s in enumerate(self.critic_stats)], axis=1))

    def predict(self, state: State, update: bool) -> tuple[Float, Float, Float, Float, Float]:
        a, c = self.features(state, update)
        probs = np.stack([probabilities(net.forward(a[:, i])[0]) for i, net in enumerate(self.actors)], axis=1)
        raw, hidden = [], []
        for i, (net, scale) in enumerate(zip(self.critics, self.scales, strict=True)):
            y, _, h = net.forward(c[:, i])
            raw.append(y[:, 0] * scale.sigma + scale.mu)
            hidden.append(h)
        return a, c, probs, np.column_stack(raw), np.stack(hidden, axis=1)

    def collect(self, episode: int, batch: int = 8, horizon: int = 200) -> Batch:
        demands = np.stack([demand_path(10000 + episode + e, horizon) for e in range(batch)])
        state = State.initial(batch)
        obs, features, actions, logs, values, rewards, entropies = [], [], [], [], [], [], []
        for d in demands.T:
            state.receive_and_serve(d)
            a, c, probs, raw, _ = self.predict(state, True)
            orders = sample(probs, self.rng)
            obs.append(a)
            features.append(c)
            values.append(raw)
            actions.append(orders)
            logs.append(np.log(np.take_along_axis(probs, orders[:, :, None], axis=2)[:, :, 0]))
            entropies.append(-(probs * np.log(np.maximum(probs, 1e-300))).sum(axis=2))
            state.place(orders)
            rewards.append(-state.cost() / 20)
        v = np.stack(values)
        count = (horizon - 1) * batch
        adv = gae(np.stack(rewards), v).reshape(count, -1)
        prior = v[:-1].reshape(count, -1)
        target = adv + prior
        return Batch(np.concatenate(obs[:-1]), np.concatenate(features[:-1]), np.concatenate(actions[:-1]),
                     np.concatenate(logs[:-1]), (adv - adv.mean(axis=0)) / (adv.std(axis=0) + 1e-8),
                     target, explained(target, prior), np.concatenate(entropies[:-1]).mean(axis=0))

    def update(self, batch: Batch) -> dict[str, object]:
        size = len(batch.old)
        y = np.empty_like(batch.target)
        for i, scale in enumerate(self.scales):
            target = batch.target[:, i]
            scale.adapt(target, self.critics[i], self.beta)
            y[:, i] = (target - scale.mu) / scale.sigma
        trace: dict[str, object] = {}
        if self.method == "happo":
            order = self.rng.permutation(len(self.actors))
            factors = sequential(self.actors, batch, order, self.rng)
            trace = {"order": order.tolist(), "factors": [
                [float(f.mean()), float(f.max()), *np.quantile(f, [0.01, 0.99]).tolist()] for f in factors]}
        for idx in minibatches(self.rng, size):
            if self.method != "happo":
                for i, actor in enumerate(self.actors):
                    actor_step(actor, batch.actor[idx, i], batch.actions[idx, i], batch.old[idx, i],
                               batch.advantage[idx, 0 if self.central else i])
            for i, critic in enumerate(self.critics):
                x = batch.critic[idx, i]
                pred, first, second = critic.forward(x)
                derivative = (pred - y[idx, i, None]) / len(idx)
                if self.critic_rate == 3e-4:
                    critic.update(x, first, second, derivative)
                else:
                    # Reuse identical Adam moments and rescale the actual parameter increment.
                    previous = [p.copy() for p in critic.params]
                    critic.update(x, first, second, derivative)
                    for p, prev in zip(critic.params, previous, strict=True):
                        p[:] = prev + (self.critic_rate / 3e-4) * (p - prev)
        return trace


def sample(prob: Float, rng: np.random.Generator) -> Int:
    draws = rng.random((*prob.shape[:2], 1))
    return np.asarray(np.minimum((draws > prob.cumsum(axis=2)).sum(axis=2), prob.shape[2] - 1), dtype=np.int64)
