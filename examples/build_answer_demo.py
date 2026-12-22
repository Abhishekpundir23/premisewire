"""Populate a new local worker journal and project a single authorized archive answer."""

import argparse
from hashlib import sha256
from pathlib import Path

from premisewire import (
    Journal,
    JournalStore,
    canonical,
    explain_build,
    parse,
    pin_build,
    read_build_publications,
)
from premisewire.github import from_capture

from .build_review_demo import capture


def record_worker(path, side, captures, *, kind="commit"):
    """Simulate the worker itself. Each new group is a separate SQLite transaction."""
    policy, _ = parse(from_capture(captures[0]))
    worker = JournalStore(path, policy, side)
    current = Journal(policy, side)
    groups = []
    seen = set()
    for observation in captures:
        _, events = parse(from_capture(observation))
        ids = {event.id for event in events}
        if ids - seen:
            groups.append(dict(kind=kind, events=sorted(ids - seen)))
            publication = Journal(policy, side, events, boundaries=groups)
            worker.apply(publication.update(current.pin), target=publication.pin)
            current = publication
            seen = ids
    return current.pin


def prepare(directory, scenario):
    """Play a real local save sequence. Only expose its endpoints to the comparison."""
    directory.mkdir()
    path = directory / "release.sqlite"
    start, unit, end = capture(), capture(unit="success"), capture("success", "success")
    left = [start, unit, end]
    right = [start, end]
    timeline = dict(
        before=left,
        together=right,
        after=[start, capture(build="success"), end],
        gap=right,
    )[scenario]
    target = record_worker(path, "right", timeline, kind="gap" if scenario == "gap" else "commit")

    # This synthetic host independently recorded the target and authorizes
    # one precise lookup. Never derive either permission from an incoming answer.
    context = pin_build(left, right, left_mode="commits")
    report = explain_build(left, right, expected=context)
    explanation = canonical(report).encode()
    scope = dict(archive="release", revision=1, explanation=sha256(explanation).hexdigest())
    permission = dict(format="premisewire/build-archive/1", target=target, **scope)
    row = read_build_publications(
        path, explanation, left, right, expected=context, permission=permission
    )
    grant = dict(
        format="premisewire/build-lookup/1",
        record=sha256(canonical(row).encode()).hexdigest(),
        **scope,
    )
    for name, value in dict(
        start=start,
        unit=unit,
        final=end,
        context=context,
        permission=permission,
        explanation=report,
        record=row,
        grant=grant,
    ).items():
        with (directory / f"{name}.json").open("xb") as f:
            f.write(canonical(value).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory to create")
    parser.add_argument(
        "--scenario", choices=("before", "together", "after", "gap"), default="together"
    )
    args = parser.parse_args()
    if args.directory.exists():
        parser.error("use a new directory")
    prepare(args.directory, args.scenario)


if __name__ == "__main__":
    main()
