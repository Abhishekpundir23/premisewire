"""Check two synthetic build histories against separate local SQLite journals."""

import argparse
from hashlib import sha256
from pathlib import Path

from premisewire import (
    answer_build,
    answer_build_followup,
    canonical,
    explain_build,
    pin_build,
    plan_build_followup,
    read_build_followup_publications,
    read_build_publications,
    verify_build_followup_answer,
)

from .build_answer_demo import record_worker
from .build_review_demo import capture

SCENARIOS = ("before", "together", "after", "gap")


def _permission(archive, target, packet):
    return dict(
        format="premisewire/build-archive/1",
        archive=archive,
        revision=1,
        target=target,
        explanation=sha256(packet).hexdigest(),
    )


def _grant(permission, row):
    return dict(
        format="premisewire/build-lookup/1",
        archive=permission["archive"],
        revision=permission["revision"],
        explanation=permission["explanation"],
        record=sha256(canonical(row).encode()).hexdigest(),
    )


def create(directory, scenario="before"):
    """Act as both archive owners for a local demo. Only the right journal varies."""
    if scenario not in SCENARIOS:
        raise ValueError("unknown save sequence")
    directory.mkdir()

    def write(name, value):
        data = canonical(value).encode()
        with (directory / f"{name}.json").open("xb") as output:
            output.write(data)
        return data

    start, final = capture(), capture("success", "success")
    build_first = [start, capture(build="success"), final]
    timeline = {
        "before": build_first,
        "together": [start, final],
        "after": [start, capture(unit="success"), final],
        "gap": [start, final],
    }[scenario]
    left_path, right_path = directory / "left.sqlite", directory / "right.sqlite"
    left_pin = record_worker(left_path, "left", build_first)
    right_pin = record_worker(
        right_path, "right", timeline, kind="gap" if scenario == "gap" else "commit"
    )

    # Give each reviewer just the two polls, without any intermediate saves.
    write("start", start)
    write("final", final)
    left, right = [start, final], [start, final]
    context = pin_build(left, right)
    write("context", context)
    explanation = write("explanation", explain_build(left, right, expected=context))
    inputs = explanation, left, right

    # Only the trusted archive owner can approve a projection from a known journal.
    permission = _permission("qa", left_pin, explanation)
    write("permission", permission)

    def lookup():
        return read_build_publications(left_path, *inputs, expected=context, permission=permission)

    row = lookup()
    grant = _grant(permission, row)
    write("record", row)
    write("grant", grant)
    checks = dict(expected=context, grant=grant, lookup=lookup)
    previous = write("previous", answer_build(*inputs, **checks))
    plan = write("plan", plan_build_followup(previous, *inputs, **checks))

    # The right archive owner authorizes the exact plan using its own publication pin.
    next_permission = _permission("release", right_pin, plan)
    write("next-permission", next_permission)

    def next_lookup():
        return read_build_followup_publications(
            right_path, plan, previous, *inputs, **checks, permission=next_permission
        )

    next_row = next_lookup()
    next_grant = _grant(next_permission, next_row)
    write("next-record", next_row)
    write("next-grant", next_grant)
    options = dict(**checks, next_grant=next_grant, next_lookup=next_lookup)
    packet = write("answer", answer_build_followup(plan, previous, *inputs, **options))
    return verify_build_followup_answer(packet, plan, previous, *inputs, **options)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory to create")
    parser.add_argument(
        "--scenario",
        choices=SCENARIOS,
        default="before",
        help="how the right desk saved Build and Unit",
    )
    args = parser.parse_args()
    if args.directory.exists():
        parser.error("use a new directory")
    result = create(args.directory, args.scenario)
    print("QA saved Build before Unit. Three orders are still possible at the release desk.")
    print(
        {
            "before": "Release saved Build before Unit.",
            "together": "Release saved Build and Unit together.",
            "after": "Release saved Build after Unit.",
            None: "The release journal has a gap, so the order is unknown.",
        }[result["answer"]]
    )
    print(
        {
            "same": "Both desks saw the build pass and their save histories match.",
            "different": "Both desks saw the build pass, but their save histories differ.",
            "uncertain": "Both desks saw the build pass. Their save order remains uncertain.",
        }[result["updated"]["evidence"]]
    )


if __name__ == "__main__":
    main()
