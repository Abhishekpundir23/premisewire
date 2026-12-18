"""Transfer changes to required jobs without dropping intermediate observations.

The collector and receiver share the feed through an acknowledged revision.
Only the trusted collector supplies the target digest. A successful rebuild
does not authorize a read or carry forward any ticket.
"""

from collections.abc import Iterator

from .github import _number, capture_run
from .model import WireError
from .observer import _bounded, _extension, _join, _Message, _source_prefix

_FORMAT = "premisewire/run-patch/1"


def _rows(capture):
    return [
        (row["id"], row["status"], row["conclusion"]) if row["id"] is not None else None
        for _, row in sorted(capture["jobs"].items())
    ]


def _last(samples):
    # Every checked prefix has an available opening, even during an outage.
    return next(sample for sample in reversed(samples) if sample is not None)


def feed_patch(feed: _Message, *, since: dict) -> dict:
    """Send one step per missing revision, relative to the last available capture."""
    full, offset, base = _source_prefix(feed, since)
    previous = _last(full["samples"][:offset])
    steps = []
    for sample in full["samples"][offset:]:
        if sample is None:
            steps.append(None)
            continue
        rerun = sample["attempt"] != previous["attempt"]
        rows = [
            [index, *row]
            for index, (old, row) in enumerate(zip(_rows(previous), _rows(sample), strict=True))
            if row is not None and (rerun or old != row)
        ]
        steps.append(
            dict(
                attempt=sample["attempt"],
                status=sample["run_status"],
                conclusion=sample["run_conclusion"],
                rows=rows,
            )
        )
        previous = sample
    packet = dict(
        format=_FORMAT,
        case=full["case"],
        offset=offset,
        base=base,
        digest=full["digest"],
        steps=steps,
    )
    _bounded(packet)
    return packet


def _from_rows(identity, attempt, status, conclusion, jobs):
    """Recompute a complete capture from the raw rows of a known run."""
    path = f"{identity['repository']}/actions/runs/{identity['run_id']}/attempts/{attempt}"
    run = {
        "url": "https://github.com/" + path,
        "headSha": identity["sha"],
        "databaseId": identity["run_id"],
        "workflowDatabaseId": identity["workflow_id"],
        "attempt": attempt,
        "status": status,
        "conclusion": conclusion,
        "jobs": jobs,
    }
    return capture_run(run, identity["sha"], list(identity["jobs"]))


def _expand(previous: dict, steps: list) -> Iterator[dict | None]:
    names = sorted(previous["jobs"])
    for step in steps:
        if step is None:
            yield None
            continue
        if type(step) is not dict or set(step) != {"attempt", "status", "conclusion", "rows"}:
            raise WireError("invalid run patch step")
        attempt = _number(step["attempt"], "attempt")
        if type(step["rows"]) is not list or len(step["rows"]) > len(names):
            raise WireError("invalid run patch rows")
        # Missing jobs in a partial rerun must not inherit old successes.
        rows = _rows(previous) if attempt == previous["attempt"] else [None] * len(names)
        last = -1
        for change in step["rows"]:
            if type(change) is not list or len(change) != 4:
                raise WireError("expected a job index and three job fields")
            index, job_id, status, conclusion = change
            if type(index) is not int or not last < index < len(names):
                raise WireError("expected increasing job indices in range")
            last = index
            row = (job_id, status, conclusion)
            if rows[index] == row or conclusion == "":
                raise WireError("redundant or noncanonical job row")
            rows[index] = row
        if step["conclusion"] == "":
            raise WireError("expected null for unfinished workflow conclusion")
        jobs = [
            dict(name=name, databaseId=row[0], status=row[1], conclusion=row[2])
            for name, row in zip(names, rows, strict=True)
            if row is not None
        ]
        previous = _from_rows(previous, attempt, step["status"], step["conclusion"], jobs)
        yield previous


def _restore_patch(patch, base, case_id, expected):
    prefix, prior, steps = _extension(patch, base, case_id, expected, _FORMAT, "steps")
    samples = list(_expand(_last(prefix), steps))
    return _join(prefix, prior, samples, case_id, expected)


def restore_patch(patch: _Message, *, base: _Message | None, case_id: str, expected: str) -> dict:
    """Rebuild the authorized full feed, including all historical checks and outages."""
    return _restore_patch(patch, base, case_id, expected)[0]


def inspect_patch(patch: _Message, *, base: _Message | None, case_id: str, expected: str) -> dict:
    """Explain every revision to a trusted host. No permission or publication changes."""
    feed, _, offset = _restore_patch(patch, base, case_id, expected)
    prefix = feed["samples"][:offset]
    previous = _last(prefix)
    unavailable = prefix[-1] is None
    events = []
    for revision, current in enumerate(feed["samples"][offset:], offset + 1):
        if current is None:
            events.append(dict(revision=revision, kind="outage"))
            unavailable = True
            continue
        changed = [
            name
            for name in sorted(previous["jobs"])
            if previous["jobs"][name] != current["jobs"][name]
        ]
        kind = "workflow"
        if previous["status"] != current["status"]:
            kind = "verdict"
        elif previous["receipt"] != current["receipt"]:
            kind = "proof"
        elif changed:
            kind = "jobs"
        elif previous["fingerprint"] == current["fingerprint"]:
            kind = "replay"
        events.append(
            dict(
                revision=revision,
                kind=kind,
                after_outage=unavailable,
                attempt=current["attempt"],
                skipped_attempts=max(0, current["attempt"] - previous["attempt"] - 1),
                before=previous["status"],
                after=current["status"],
                jobs=changed,
                receipt_current=previous["receipt"] == current["receipt"],
            )
        )
        previous = current
        unavailable = False
    return dict(
        format="premisewire/run-impact/1",
        case=case_id,
        offset=offset,
        digest=expected,
        revision=len(feed["samples"]),
        events=events,
    )
