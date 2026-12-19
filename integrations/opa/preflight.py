"""Check a pinned Wire and Rego release policy pair on all 27 synthetic fact triples."""

import argparse
import sys
from hashlib import sha256
from itertools import product
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.challenge_cli import _Once
from premisewire.interval_policy import MAX_POLICY, _policy
from premisewire.policy_queue import _derive, _digest
from premisewire.review_contract import MAX_REGO, Rego, _answers

from .adapter import GOALS, LocalOPA


def inspect_pair(wire: bytes, rego: bytes, *, wire_pin: str, rego_pin: str, evaluate: Rego) -> dict:
    """Return a candidate contract or the first disagreement and total rows affected.

    A match covers this execution on synthetic inputs. It grants no permissions.
    Use a trusted, deterministic evaluator and two independently approved digests.
    """
    policy = _policy(wire, _digest(wire_pin), GOALS[0])
    if not set(GOALS).issubset(rule.head.removeprefix("!") for rule in policy.rules):
        raise WireError("expected all four release goals")
    if (
        type(rego) is not bytes
        or not 1 <= len(rego) <= MAX_REGO
        or sha256(rego).hexdigest() != _digest(rego_pin)
    ):
        raise WireError("expected approved Rego bytes")

    combinations = mismatches = 0
    first = None
    for current, steady, citation in product(("yes", "no", "unknown"), repeat=3):
        facts = dict(current=current, continuous=steady, citation=citation)
        states, _ = _derive(facts, policy)
        answers = _answers(evaluate(rego, facts.copy()), GOALS)
        combinations += 1
        for answer in answers:
            goal, status = answer["goal"], answer["status"]
            if states[goal] != status:
                if first is None:
                    first = dict(facts=facts, goal=goal, wire=states[goal], rego=status)
                mismatches += 1
                break  # Count each fact triple once, even when several goals differ.

    if mismatches:
        return dict(action="differ", combinations=combinations, mismatches=mismatches, first=first)
    contract = dict(wire=wire_pin, rego=rego_pin, goals=list(GOALS))
    return dict(action="matched", combinations=combinations, contract=contract)


def _read(path, limit):
    with path.open("rb") as stream:
        return stream.read(limit + 1)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise WireError("invalid preflight arguments")


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("opa", type=Path, help="path to a trusted OPA v1 executable")
    for engine in ("wire", "rego"):
        parser.add_argument(f"--{engine}", type=Path, required=True, action=_Once)
        parser.add_argument(f"--{engine}-pin", required=True, action=_Once)
    try:
        args = parser.parse_args(argv)
        result = inspect_pair(
            _read(args.wire, MAX_POLICY),
            _read(args.rego, MAX_REGO),
            wire_pin=args.wire_pin,
            rego_pin=args.rego_pin,
            evaluate=LocalOPA(args.opa),
        )
    except (WireError, OSError):
        print("release policy preflight failed", file=sys.stderr)
        return 2
    print(canonical(result))
    return int(result["action"] == "differ")


if __name__ == "__main__":
    sys.exit(main())
