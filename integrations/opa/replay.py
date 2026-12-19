"""Compare four goal statuses on held-out histories with a local OPA executable."""

import argparse
import subprocess
from collections import Counter
from pathlib import Path

from experiments.interval.corpus import cases
from experiments.policy_queue.fixtures import direct, request
from premisewire.policy_queue import decide_queue
from premisewire.protocol import canonical, decode
from premisewire.review_interval import review_interval

_POLICY = Path(__file__).with_name("release.rego")
_GOALS = ("review.required", "release.approved", "citation.reusable", "rerun.required")


def _checked(case):
    authority, files = request(case, 4, 1)
    result = decide_queue(lambda: authority, lambda: case.feed, files.__getitem__)
    if result != direct(case, authority, files):
        raise ValueError("queue differs from the application lookup")
    if case.grant != "both":
        if result != {"action": "deny"}:
            raise ValueError("restricted history disclosed")
        return None
    verified = review_interval(
        case.feed,
        case_id=authority["case"],
        expected=authority["expected"],
        opening=authority["opening"],
        grant=authority["grant"],
    )
    facts = {key: verified[key] for key in ("current", "continuous", "citation")}
    if facts != case.truth:
        raise ValueError("verified facts differ from raw history labels")
    expected = {answer["goal"]: answer["status"] for answer in result["answers"]}
    if tuple(expected) != _GOALS:
        raise ValueError("unexpected release questions")
    return facts, expected


def replay(opa):
    inputs, expected = [], []
    withheld = 0
    for case in cases():
        if case.split != "test":
            continue
        checked = _checked(case)
        if checked is None:
            withheld += 1
            continue
        facts, answers = checked
        inputs.append(facts)
        expected.append(answers)
    if (len(inputs), withheld) != (72, 6):
        raise ValueError("unexpected history count")
    if len({canonical(facts) for facts in inputs}) != 8:
        raise ValueError("unexpected number of distinct fact combinations")
    # Send only three verified facts per authorized history, without labels or pins.
    output = subprocess.run(
        [
            str(opa.resolve(strict=True)),
            "eval",
            "--fail",
            "--strict",
            "--strict-builtin-errors",
            "--format=raw",
            "--data",
            str(_POLICY),
            "--stdin-input",
            "data.release.decisions",
        ],
        input=canonical(inputs).encode(),
        stdout=subprocess.PIPE,
        env={},
        check=True,
        timeout=30,
    )
    answers = decode(output.stdout)
    if answers != expected:
        raise ValueError("Rego and PremiseWire decisions differ")
    counts = Counter(status for row in answers for status in row.values())
    return dict(
        histories=len(inputs), withheld=withheld, matched=sum(counts.values()), status=counts
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opa", type=Path, help="path to a trusted OPA v1 executable")
    print(canonical(replay(parser.parse_args().opa)))
