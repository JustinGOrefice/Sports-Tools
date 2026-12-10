"""Command-line entry point."""

import argparse
from collections.abc import Sequence

from sports_tools import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sports-tools", description="Sports Tools")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("name", nargs="?", default="world", help="who to greet")
    return parser


def greet(name: str) -> str:
    return f"Hello, {name}!"


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    print(greet(args.name))
    return 0
