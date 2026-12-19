"""Compile a reviewed deterministic Rego policy or check a separately approved artifact."""

import argparse
import sys
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.challenge_cli import _Once
from premisewire.decision_table import MAX_TABLE, compile_table, prepare_table
from premisewire.review_contract import MAX_REGO

from .adapter import GOALS, LocalOPA


def _read(path, limit):
    with path.open("rb") as stream:
        return stream.read(limit + 1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("opa", type=Path, help="trusted OPA v1 executable")
    parser.add_argument(
        "--rego", action=_Once, type=Path, required=True, help="approved policy file"
    )
    parser.add_argument(
        "--rego-pin", action=_Once, required=True, help="independently approved source digest"
    )
    parser.add_argument(
        "--check", action=_Once, type=Path, help="compare against this approved table"
    )
    parser.add_argument(
        "--table-pin", action=_Once, help="independent table digest required with --check"
    )
    args = parser.parse_args(argv)
    if (args.check is None) != (args.table_pin is None):
        parser.error("use --check and --table-pin together")
    try:
        goals = list(GOALS)
        if args.check is not None:
            candidate = _read(args.check, MAX_TABLE)
            binding = dict(artifact=args.table_pin, rego=args.rego_pin, goals=goals)
            prepare_table(candidate, binding)
        result = compile_table(
            _read(args.rego, MAX_REGO),
            rego_pin=args.rego_pin,
            goals=goals,
            evaluate=LocalOPA(args.opa),
        )
    except (OSError, WireError):
        print("release table validation failed", file=sys.stderr)
        return 2
    if args.check is None:
        sys.stdout.buffer.write(result)
        return 0
    if candidate != result:
        print(canonical(dict(action="differ")))
        return 1
    print(canonical(dict(action="matched", table=binding)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
