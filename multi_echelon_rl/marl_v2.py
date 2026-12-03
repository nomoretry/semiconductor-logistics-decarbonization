"""Command-line entry for the serial inventory information experiment."""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .replay import read
from .replay_v2 import LL, freeze, gate, verify
from .training_v2 import controls, fit, write_json


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    pilot = sub.add_parser("pilot")
    pilot.add_argument("directory", type=Path)
    control = sub.add_parser("controls")
    control.add_argument("directory", type=Path)
    formal = sub.add_parser("train-ll")
    timing = sub.add_parser("timing")
    timing.add_argument("directory", type=Path)
    training = sub.add_parser("train-remaining")
    training.add_argument("count", type=int, choices=(6, 10))
    training.add_argument("budget", type=Path)
    evaluation = sub.add_parser("evaluate")
    evaluation.add_argument("gate_commit")
    evaluation.add_argument("weights_commit")
    evaluation.add_argument("count", type=int, choices=(6, 10))
    for p in (pilot, formal, timing, training):
        p.add_argument("--beta", type=float, choices=(0.003, 0.01), default=0.01)
        p.add_argument("--critic-rate", type=float, choices=(0.0003, 0.001), default=0.0003)
        p.add_argument("--output-scale", type=float, choices=(1.0, 0.01), default=1.0)
    sub.add_parser("gate")
    sub.add_parser("verify")
    args = parser.parse_args()
    if args.command == "pilot":
        result = fit("ll", 0, 160_000, args.directory, args.beta, args.critic_rate, args.output_scale)
        print(json.dumps(result, allow_nan=False))
    elif args.command == "controls":
        controls(args.directory)
    elif args.command == "train-ll":
        with ProcessPoolExecutor(max_workers=4) as executor:
            jobs = [executor.submit(fit, "ll", seed, 1_000_000, LL, args.beta, args.critic_rate,
                                    args.output_scale) for seed in range(10)]
            for job in jobs:
                result = job.result()
                print(result["method"], result["seed"], result["seconds"], flush=True)
    elif args.command == "gate":
        result = gate()
        write_json(LL / "gate.json", result)
        freeze(LL)
        print(json.dumps({k: v for k, v in result.items() if k != "rows"}))
    elif args.command == "timing":
        from .budget_v2 import timing as measure

        measure(args.directory, args.beta, args.critic_rate, args.output_scale)
    elif args.command == "train-remaining":
        from .budget_v2 import remaining

        remaining(args.count, read(args.budget), args.beta, args.critic_rate, args.output_scale)
    elif args.command == "evaluate":
        from .evaluation_v2 import TEST, run

        run(args.gate_commit, args.weights_commit, args.count)
        freeze(TEST)
    else:
        print(json.dumps(verify()))


if __name__ == "__main__":
    main()
