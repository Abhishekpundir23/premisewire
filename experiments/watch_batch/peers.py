"""Exercise the independent Node.js implementation on the same synthetic schedules."""

import argparse
import json
import subprocess
from dataclasses import asdict
from pathlib import Path

from premisewire import canonical

from ..journal.schedules import require
from . import PLAN, prepare, verify_plan
from .reference import expected
from .routes import SCHEDULES, build
from .timing import summarize


def _vector(spec):
    saved, end, key = prepare(spec)
    case = build(spec)
    later = case.later
    correction = expected(spec, case, end, later)
    return dict(
        name=spec.name,
        policy=asdict(case.policy),
        receiver=end.receiver,
        goals=case.goals,
        plan=key.plan,
        prefix=saved.journal.update().hex(),
        inline=end.update(saved.pin).hex(),
        cached=end.update(saved.pin, cached=True).hex(),
        report=key.report,
        receipts=[key.receipts[g] for g in case.goals],
        extra=later.update(end.pin).hex(),
        follow=correction.report,
        closing=[correction.receipts[g] for g in case.goals],
    )


def vectors():
    verify_plan()
    return [_vector(spec) for spec in SCHEDULES]


def compare(*, timing=False):
    cases = vectors()
    names = [row["name"] for row in cases]
    cmd = ["node", str(Path(__file__).with_name("peer.mjs"))]
    if timing:
        cmd.append("--timing")
    data = json.loads(subprocess.check_output(cmd, input=canonical(cases).encode(), timeout=120))
    if timing:
        require(list(data["cases"]) == names, "different timing schedules")
        return dict(plan=PLAN, **data, summary=summarize(data["cases"]))
    require(data == names, "incomplete Node replay")
    return dict(plan=PLAN, verified=data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--timing", action="store_true", help="measure the three methods in Node.js")
    modes.add_argument(
        "--vectors", action="store_true", help="print the inputs and reference results"
    )
    args = parser.parse_args()
    print(canonical(vectors() if args.vectors else compare(timing=args.timing)))
