"""Evaluation CLI.

python -m cull.evaluation db         reviewed folders in Postgres (`make eval`, local only)
"""

from __future__ import annotations

import argparse
import os

from cull.db import make_sessionmaker
from cull.evaluation.report import evaluate, to_markdown
from cull.evaluation.source import reviewed_pairs
from cull.settings import load_settings


def _db() -> int:
    sessions = make_sessionmaker(load_settings(os.environ).database_url)
    with sessions() as s:
        pairs, errors, folders = reviewed_pairs(s)
    print(to_markdown(evaluate(pairs, errors, folders), "cull evaluation — reviewed folders"))
    return 0


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m cull.evaluation")
    sub = p.add_subparsers(dest="mode", required=True)
    sub.add_parser("db", help="report on reviewed folders (exported from the UI)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.mode == "db":
        return _db()
    raise AssertionError(args.mode)


if __name__ == "__main__":
    raise SystemExit(main())
