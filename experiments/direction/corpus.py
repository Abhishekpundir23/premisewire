"""Matched historical changes. Only the reverse receipt examples are counterfactual."""

from dataclasses import dataclass
from hashlib import sha256

from premisewire import canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture
from premisewire.review_cause import explain_review, verify_review_cause

from ..recheck import _observation

_OUTCOMES = ("success", "failure", "skipped")
_PAIRS = (("success", "failure"), ("success", "skipped"), ("failure", "skipped"))


@dataclass(frozen=True)
class Case:
    key: str
    pair: str
    split: str
    row: dict
    field: str
    before: str | bool
    after: str | bool
    counterfactual: bool = False


def _id(label):
    return "n" + sha256(label.encode()).hexdigest()[:12]


def _history(run, revision, source, destination):
    """The note opens immediately before the edge. A later attempt returns to the old status."""
    prefix = [_OUTCOMES[(run + i) % 3] for i in range(revision - 2)]
    return [
        _capture(run, "c" * 40, 90360, i, "success", tests, "success")
        for i, tests in enumerate([*prefix, source, destination, source], 1)
    ]


def _checked(key, pair, split, field, samples):
    feed = build_feed(case_id=key, samples=samples)
    opening = build_feed(case_id=key, samples=samples[:-2])
    base, changed = samples[-3:-1]
    select = "status" if field == "status" else "receipt"
    note = dict(
        id=pair,
        instance="first",
        version=1,
        select=select,
        grant=select,
        confirmed=select,
        baseline=base["fingerprint"],
        opening=dict(
            case=key,
            revision=len(samples) - 2,
            fingerprint=base["fingerprint"],
            digest=opening["digest"],
        ),
        seen=None,
    )
    host = dict(case_id=key, expected=feed["digest"], reviewer="mira", note=note)
    wire = canonical(explain_review(feed, **host))
    checked = verify_review_cause(wire, feed, **host)
    row = dict(id=pair, attention=checked["attention"], cause=checked["cause"])

    # The independent calculation uses only attempt numbers and required job records.
    before, after = (_observation(base, sample)[field] for sample in (base, changed))
    cause = dict(kind="change", revision=len(samples) - 1, fields={field: [before, after]})
    if before == after or canonical(row) != canonical(dict(id=pair, attention="new", cause=cause)):
        raise ValueError("review disagrees with the job-derived transition")
    return Case(key, pair, split, row, field, before, after)


def _mirror(expiry):
    """Reverse only the display values. The feed cannot undo an attempt or completed job."""
    field = expiry.field
    cause = dict(expiry.row["cause"], fields={field: [expiry.after, expiry.before]})
    return Case(
        _id("mirror/" + expiry.key),
        expiry.pair,
        expiry.split,
        dict(expiry.row, cause=cause),
        field,
        expiry.after,
        expiry.before,
        counterfactual=True,
    )


def cases() -> tuple[Case, ...]:
    """Eight revision blocks, each with three status pairs and one receipt pair."""
    records = []
    for block in range(8):
        split = "development" if block < 2 else "heldout"
        revision = block + 3
        for index, (a, b) in enumerate(_PAIRS):
            pair = _id(f"direction/{block}/{index}")
            for j, (source, destination) in enumerate(((a, b), (b, a))):
                run = 7650000 + block * 10 + 2 * index + j
                samples = _history(run, revision, source, destination)
                records.append(_checked(_id(str(run)), pair, split, "status", samples))
        # A rerun of identical job outcomes keeps status but expires the original receipt.
        run = 7650000 + block * 10 + 6
        same = _OUTCOMES[block % 3]
        samples = _history(run, revision, same, same)
        pair = _id(f"direction/{block}/3")
        expiry = _checked(_id(str(run)), pair, split, "receipt_current", samples)
        records.extend((expiry, _mirror(expiry)))
    return tuple(sorted(records, key=lambda record: record.key))
