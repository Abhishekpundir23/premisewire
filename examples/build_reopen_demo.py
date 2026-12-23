"""Reopen a synthetic two-answer review against the current local SQLite journals."""

import argparse
from pathlib import Path

from premisewire import (
    bookmark_build_followup_journals,
    canonical,
    pin_build,
    read_build_followup_publications,
    read_build_publications,
    refresh_build_followup_journals,
)
from premisewire.protocol import _hash, decode

from .build_answer_demo import record_worker
from .build_followup_demo import _grant
from .build_followup_demo import create as accept_original
from .build_review_demo import capture

SCENARIOS = (
    "current",
    "first",
    "corrected",
    "gap",
    "withdrawn-first",
    "withdrawn-second",
    "missing",
    "swapped",
    "recaptured",
    "renewed",
)


def create(directory, scenario="corrected"):
    """Act as both archive owners. Keep the accepted files separate from the live check."""
    if scenario not in SCENARIOS:
        raise ValueError("unrecognized example")
    accept_original(directory, "before")

    def data(name):
        return (directory / f"{name}.json").read_bytes()

    def load(name):
        return decode(data(name))

    def write(name, value):
        with (directory / f"{name}.json").open("xb") as out:
            out.write(canonical(value).encode())

    start, final = load("start"), load("final")
    polls = [start, final]
    expected = load("context")
    inputs = data("explanation"), polls, polls
    plan, first = data("plan"), data("previous")
    review = data("answer"), plan, first, *inputs

    def decision(prefix):
        return dict(
            format="premisewire/build-authority/1",
            generation=1,
            context=_hash(expected),
            permission=load(prefix + "permission"),
            grant=load(prefix + "grant"),
        )

    # At acceptance both journals say Build was saved before Unit.
    pair = dict(
        format="premisewire/build-followup-authority/1",
        first=decision(""),
        second=decision("next-"),
    )
    write("saved-authority", pair)
    bookmark = bookmark_build_followup_journals(
        directory / "left.sqlite",
        directory / "right.sqlite",
        *review,
        expected=expected,
        authority=lambda: load("saved-authority"),
    )
    write("bookmark", bookmark)

    # Simulate the current local saves and the owners' independent approvals.
    separate = [start, capture(build="success"), final]
    qa, release = directory / "journal.sqlite", directory / "next-journal.sqlite"
    qa_pin = record_worker(qa, "left", polls if scenario == "first" else separate)
    if scenario != "missing":
        release_pin = record_worker(
            release,
            "right",
            polls if scenario in ("corrected", "gap", "swapped") else separate,
            kind="gap" if scenario == "gap" else "commit",
        )

    def read_qa():
        return read_build_publications(
            qa, *inputs, expected=expected, permission=pair["first"]["permission"]
        )

    if scenario == "first":
        permission = dict(pair["first"]["permission"], revision=2, target=qa_pin)
        row = read_build_publications(qa, *inputs, expected=expected, permission=permission)
        pair["first"].update(generation=2, permission=permission, grant=_grant(permission, row))
    elif scenario in ("corrected", "gap"):
        permission = dict(pair["second"]["permission"], revision=2, target=release_pin)
        row = read_build_followup_publications(
            release,
            plan,
            first,
            *inputs,
            expected=expected,
            grant=pair["first"]["grant"],
            lookup=read_qa,
            permission=permission,
        )
        pair["second"].update(generation=2, permission=permission, grant=_grant(permission, row))
    elif scenario in ("withdrawn-first", "withdrawn-second"):
        pair[scenario.removeprefix("withdrawn-")].update(generation=2, permission=None, grant=None)
    elif scenario == "recaptured":
        context = pin_build(polls, [*polls, final])
        pair["second"].update(generation=2, context=_hash(context), permission=None, grant=None)
    elif scenario == "renewed":
        pair["second"]["generation"] = 2
    # In the swapped example the second journal changed without a matching approval.
    write("authority", pair)

    def check(verify=None):
        return refresh_build_followup_journals(
            qa,
            release,
            *review,
            expected=expected,
            bookmark=load("bookmark"),
            authority=lambda: load("authority"),
            verify=verify,
        )

    write("refresh", check())
    return check(data("refresh"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory to create")
    parser.add_argument("--scenario", choices=SCENARIOS, default="corrected")
    args = parser.parse_args()
    if args.directory.exists():
        parser.error("use a new directory")
    result = create(args.directory, args.scenario)
    print("At acceptance both desks saved Build before Unit.")
    print(f"Recheck status is {result['status']}.")
    if result["current"] is not None:
        evidence = result["current"]["updated"]["evidence"]
        print(f"Current comparison is {'the same' if evidence == 'same' else evidence}.")
    elif result["status"] == "replan":
        print("QA corrected its answer. The old plan is retired. Release was not consulted.")
    else:
        print("The review has no current comparison to display.")


if __name__ == "__main__":
    main()
