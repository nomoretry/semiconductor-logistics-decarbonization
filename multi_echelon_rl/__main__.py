"""Offline experiment entry point. Run from the repository root."""
from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    tune = commands.add_parser("tune")
    tune.add_argument("method", choices=("installation", "echelon"))
    tune.add_argument("directory", type=Path)
    gate = commands.add_parser("gate")
    gate.add_argument("directory", type=Path)
    gate.add_argument("scratch", type=Path)
    gate.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    from . import study

    if args.command == "tune":
        study.tune(args.directory, args.method)
    else:
        study.gate(args.directory, args.scratch, args.workers)


if __name__ == "__main__":
    main()
