"""Create a previous review and an independent, active SQLite journal for a local recheck."""

import argparse
from pathlib import Path

from premisewire import (
    answer_build,
    bookmark_build_answer,
    canonical,
    pin_build,
    read_build_publications,
)
from premisewire.protocol import _hash, decode

from .build_answer_demo import prepare, record_worker

SCENARIOS = (
    "current",
    "corrected",
    "renewed",
    "gap",
    "withdrawn",
    "swapped",
    "missing",
    "recaptured",
)


def create(directory, scenario):
    if scenario not in SCENARIOS:
        raise ValueError("unrecognized example")
    # The host checked a real two-save local journal when the report arrived.
    prepare(directory, "before")

    def load(name):
        return decode((directory / f"{name}.json").read_bytes())

    def write(name, value):
        with (directory / f"{name}.json").open("xb") as f:
            f.write(canonical(value).encode())

    left = [load(x) for x in ("start", "unit", "final")]
    right = left[::2]
    expected = load("context")
    explanation = (directory / "explanation.json").read_bytes()
    inputs = explanation, left, right
    grant, permission = load("grant"), load("permission")
    options = dict(expected=expected, grant=grant, lookup=lambda: load("record"))
    answer = answer_build(*inputs, **options)
    write("previous", answer)
    saved = bookmark_build_answer(canonical(answer).encode(), *inputs, **options)
    write("bookmark", saved)

    # The active worker has its own journal. Model an operator correcting
    # the record, losing the first save, or failing to update the approval.
    path = directory / "active.sqlite"
    if scenario != "missing":
        records = right if scenario in ("corrected", "gap", "swapped") else left
        kind = "gap" if scenario == "gap" else "commit"
        target = record_worker(path, "right", records, kind=kind)
    if scenario in ("corrected", "renewed", "gap"):
        permission = dict(permission, revision=2, target=target)
        row = read_build_publications(path, *inputs, expected=expected, permission=permission)
        grant = dict(grant, revision=2, record=_hash(row))
    context = expected
    if scenario == "recaptured":
        context = pin_build(left, [*right, right[-1]], left_mode="commits")
    if scenario in ("withdrawn", "recaptured"):
        grant = permission = None
    write(
        "authority",
        dict(
            format="premisewire/build-authority/1",
            generation=2,
            context=_hash(context),
            permission=permission,
            grant=grant,
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory to create")
    parser.add_argument("--scenario", choices=SCENARIOS, default="corrected")
    args = parser.parse_args()
    if args.directory.exists():
        parser.error("use a new directory")
    create(args.directory, args.scenario)


if __name__ == "__main__":
    main()
