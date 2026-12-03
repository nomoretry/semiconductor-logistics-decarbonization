"""Greedy saturation and sampled long-return diagnostics, with frozen inputs."""
from __future__ import annotations

import numpy as np

from .environment import Float, State, demand_path
from .learning import Learner, probabilities
from .learning_v2 import Policy, explained, sample


def predictions(model: Policy | Learner, state: State) -> tuple[Float, Float, Float]:
    if isinstance(model, Policy):
        _, _, prob, raw, hidden = model.predict(state, False)
        return prob, raw, hidden
    x = model.features(state, False)
    prob = np.stack([probabilities(actor.forward(x[:, i])[0]) for i, actor in enumerate(model.actors)], axis=1)
    outputs = [critic.forward(x[:, i]) for i, critic in enumerate(model.critics)]
    return prob, np.column_stack([y[:, 0] for y, _, _ in outputs]), np.stack([h for _, _, h in outputs], axis=1)


def greedy(model: Policy | Learner, paths: range) -> tuple[list[int], list[float], list[float]]:
    demand = np.stack([demand_path(s) for s in paths])
    state = State.initial(len(paths))
    costs = np.zeros(len(paths), dtype=np.int64)
    saturated = np.zeros(len(model.critics), dtype=np.int64)
    always = np.ones((len(model.critics), 64), dtype=bool)
    for d in demand.T:
        state.receive_and_serve(d)
        prob, _, hidden = predictions(model, state)
        absolute = np.abs(hidden)
        saturated += (absolute > 0.99).sum(axis=(0, 2))
        always &= (absolute > 0.999).all(axis=0)
        state.place(prob.argmax(axis=2))
        costs += state.cost()
    return costs.tolist(), (saturated / (demand.size * 64)).tolist(), always.mean(axis=1).tolist()


def long_ev(model: Policy | Learner, seed: int) -> list[float]:
    demand = np.stack([demand_path(s, 600) for s in range(4100, 4120)])
    state = State.initial(len(demand))
    rng = np.random.default_rng(np.random.SeedSequence([4100, seed]))
    rewards = np.empty((600, len(demand)))
    values = []
    for t, d in enumerate(demand.T):
        state.receive_and_serve(d)
        prob, raw, _ = predictions(model, state)
        if t < 200:
            values.append(raw)
        state.place(sample(prob, rng))
        rewards[t] = -state.cost() / 20
    returns = rewards.copy()
    for t in reversed(range(599)):
        returns[t] += 0.99 * returns[t + 1]
    return list(map(float, explained(returns[:200].reshape(-1, 1), np.concatenate(values))))
