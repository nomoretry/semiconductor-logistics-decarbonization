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
    archive = commands.add_parser("archive-selection")
    archive.add_argument("directory", type=Path)
    commands.add_parser("verify")
    args = parser.parse_args()
    if args.command == "verify":
        import json

        from .replay import verify

        print(json.dumps(verify(), sort_keys=True))
        return
    from . import study

    if args.command == "tune":
        study.tune(args.directory, args.method)
    elif args.command == "archive-selection":
        study.archive_selection(args.directory)
    else:
        study.gate(args.directory, args.scratch, args.workers)


if __name__ == "__main__":
    main()
