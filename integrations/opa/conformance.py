"""Compare four release goals on every synthetic ternary input, including unreachable ones."""

import argparse
from itertools import product
from pathlib import Path

from experiments.contracts.scenarios import PINS, files, fixture
from premisewire.interval_policy import _policy
from premisewire.policy_queue import _derive
from premisewire.protocol import canonical

from .adapter import GOALS, LocalOPA


def _pair(wire, rego, results):
    rows = different = 0
    for left, right in results:
        expected, actual = left[wire], right[rego]
        rows += expected != actual
        different += sum(expected[key] != actual[key] for key in GOALS)
    return dict(
        wire=wire,
        rego=rego,
        rows_equal=len(results) - rows,
        rows_different=rows,
        statuses_equal=len(results) * len(GOALS) - different,
        statuses_different=different,
    )


def compare(evaluate):
    """Count agreement for matched and deliberately split policy revisions.

    This exercises the two rule evaluators only. Some inputs cannot occur on
    an actual feed. Equality on a particular input cannot verify a rollout.
    """
    store = files()
    rules = {v: _policy(store[pins["wire"]], pins["wire"], GOALS[0]) for v, pins in PINS.items()}
    results = []
    for current, steady, citation in product(("yes", "no", "unknown"), repeat=3):
        facts = dict(current=current, continuous=steady, citation=citation)
        wire, rego = {}, {}
        for version, pins in PINS.items():
            raw = store[pins["rego"]]
            expected = fixture(raw, facts)
            wire[version], _ = _derive(facts, rules[version])
            rego[version] = evaluate(raw, facts.copy())
            if wire[version] != expected or rego[version] != expected:
                raise ValueError(f"release policy differs from the application for {version}")
        results.append((wire, rego))
    return dict(
        synthetic=dict(
            combinations=len(results),
            goals=len(GOALS),
            pairs=[_pair(w, r, results) for w, r in product(PINS, repeat=2)],
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opa", type=Path, help="path to a trusted OPA v1 executable")
    print(canonical(compare(LocalOPA(parser.parse_args().opa))))
