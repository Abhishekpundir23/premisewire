"""Compare the first relevant event with a last-pair summary and a replay of job records."""

import platform
from collections import Counter
from hashlib import sha256
from itertools import product
from statistics import median
from time import perf_counter_ns

from premisewire import WireError, canonical, review_cause
from premisewire.observer import build_feed
from premisewire.protocol import decode

from ..recheck import _FIELDS, _control, _observation
from ..review_updates import _checkpoint, _note, _samples

_FORMAT = "premisewire/review-cause/1"


def _wire(value):
    return canonical(value).encode()


def _inputs(case, samples, select, *, opening=1, baseline=1, previous=1, before=None, now=None):
    """Simulate a trusted host. A displayed position is independent of the reader under test."""
    feed = build_feed(case_id=case, samples=samples)
    if feed["samples"] != samples:
        raise ValueError("schedule includes a duplicated observation")
    note = _note(case, samples, "brief", select, opening, baseline)
    old_grant, old_confirmed = before or (select, select)
    prior = note | dict(grant=old_grant, confirmed=old_confirmed)
    seen = None
    if previous is not None:
        digest = build_feed(case_id=case, samples=samples[:previous])["digest"]
        seen = _checkpoint(prior, previous, digest)
    grant, confirmed = now or (select, select)
    version = 1 + int((old_grant, old_confirmed) != (grant, confirmed))
    note.update(grant=grant, confirmed=confirmed, version=version, seen=seen)
    host = dict(case_id=case, expected=feed["digest"], reviewer="mira", note=note)
    return _wire(feed), host


def _first(rows, start, fields):
    """Find each field's first departure from its initial value, stopping at any gap."""
    if len(rows) < 2:
        return None
    if rows[0] is None:
        return dict(kind="restored", revision=start + 1)
    limit = rows.index(None) if None in rows else len(rows)
    positions = {}
    for key in fields:
        for i in range(1, limit):
            if rows[i][key] != rows[0][key]:
                positions[key] = i
                break
    if positions:
        i = min(positions.values())
        changes = {k: [rows[0][k], rows[i][k]] for k in positions if positions[k] == i}
        return dict(kind="change", revision=start + i, fields=changes)
    if limit < len(rows):
        return dict(kind="lost", revision=start + limit)
    return None


def _reference(samples, note):
    """Compute attention and the earliest event directly from the scheduled job observations."""
    select, grant, confirmed = note["select"], note["grant"], note["confirmed"]
    seen = note["seen"]
    opening = note["opening"]["revision"]
    held = grant not in ("both", select) or confirmed != select
    if not held:
        base = next(s for s in samples[:opening] if s and s["fingerprint"] == note["baseline"])
        observations = [_observation(base, s) for s in samples[opening - 1 :]]
        if _control("jobs", observations, select, grant, confirmed)["action"] == "retain":
            return "clear", None
    if seen and (grant, confirmed) != (seen["grant"], seen["confirmed"]):
        return "new", dict(kind="access")
    if held:
        return ("open", None) if seen else ("new", dict(kind="withheld"))
    start = seen["revision"] if seen else opening
    cause = _first(observations[start - opening :], start, _FIELDS[select])
    return ("new" if cause else "open"), cause


def _expected(samples, host):
    attention, cause = _reference(samples, host["note"])
    context = [_FORMAT, host["case_id"], host["expected"], host["reviewer"], host["note"]]
    return dict(
        format=_FORMAT, context=sha256(_wire(context)).hexdigest(), attention=attention, cause=cause
    )


def _check(samples, feed, host):
    expected = _expected(samples, host)
    packet = review_cause.explain_review(feed, **host)
    if _wire(packet) != _wire(expected):
        raise ValueError(f"job reference mismatch for {host['case_id']}")
    checked = review_cause.verify_review_cause(_wire(packet), feed, **host)
    if _wire(checked) != _wire(expected):
        raise ValueError(f"verifier mismatch for {host['case_id']}")
    return packet


def _jobs(sample):
    if sample is None:
        return None
    jobs = {
        name: {k: job[k] for k in ("id", "status", "conclusion")}
        for name, job in sample["jobs"].items()
    }
    return dict(attempt=sample["attempt"], jobs=jobs)


def _comparison(states, samples, select, previous):
    """Score only the first event. The comparison packets lack a verifier."""
    feed, host = _inputs("grid", samples, select, previous=previous)
    packet = _check(samples, feed, host)
    fields = _FIELDS[select]

    def control(name, rows):
        # All controls get a context digest of the same width as the checked packet.
        return _wire(
            dict(format="premisewire/review-" + name + "/1", context=packet["context"], rows=rows)
        )

    jobs = control("jobs", [_jobs(s) for s in samples])
    raw = decode(jobs)["rows"]
    observations = [_observation(raw[0], row) for row in raw]
    projected = [{k: row[k] for k in fields} if row else None for row in observations]
    interval = control("span", projected[previous - 1 :])
    pair = control("pair", projected[-2:])
    start = len(samples) - 1
    choices = dict(
        jobs=_first(observations[previous - 1 :], previous, fields),
        interval=_first(decode(interval)["rows"], previous, fields),
        pair=_first(decode(pair)["rows"], start, fields),
        checked=packet["cause"],
    )
    truth = _reference(samples, host["note"])[1]
    needed = {
        (revision, key)
        for key in (truth or {}).get("fields", {})
        for revision in (truth["revision"] - 1, truth["revision"])
    }

    def extra(offset):
        return sum(
            (i, key) not in needed
            for i, row in enumerate(projected[offset - 1 :], offset)
            if row
            for key in row
        )

    return dict(
        states=states,
        select=select,
        previous=previous,
        attention=packet["attention"],
        cause=truth,
        choices=choices,
        sizes=dict(
            jobs=len(jobs), interval=len(interval), pair=len(pair), checked=len(_wire(packet))
        ),
        job_records=sum(len(r["jobs"]) for r in raw if r),
        inferable_unselected=(len(raw) - raw.count(None)) * (2 - len(fields)),
        interval_extra_values=extra(previous),
        pair_extra_values=extra(start),
    )


def _grid():
    for run, seq in enumerate(product("PF-", repeat=4), 9351):
        states = "".join(seq)
        if states.startswith("-") or "--" in states:
            continue
        samples = _samples(run, states)
        for select in _FIELDS:
            for previous in (1, 2, 3):
                yield _comparison(states, samples, select, previous)


def _cases():
    """Additional cases deliberately excluded from the balanced comparison."""
    return [
        ("hidden-pass", "FFPFF", "status", dict(previous=2)),
        ("separate-fields", "PPF", "both", {}),
        ("tied-fields", "PFF", "both", {}),
        ("obsolete", "PPF", "receipt", dict(opening=2, previous=2)),
        ("recent-baseline", "PPF", "receipt", dict(opening=2, previous=2, baseline=2)),
        ("later-display", "PFFP", "both", dict(previous=2)),
        ("repeat", "PFFF", "both", dict(previous=2)),
        ("first", "PFF", "status", dict(previous=None)),
        ("interruption", "PP-FF", "both", dict(previous=2)),
        ("restoration", "P-PF", "status", dict(previous=2)),
        ("stable-outage", "P-", "status", dict(previous=2)),
        ("after-gap", "P-FFP", "status", dict(previous=3)),
        ("withdrawn", "PFF", "status", dict(now=("none", "status"))),
        ("narrowed", "PF", "status", dict(before=("both", "status"), previous=2)),
        ("unconfirmed", "PF", "status", dict(now=("status", None))),
        ("first-held", "PF", "both", dict(previous=None, now=("receipt", "both"))),
        ("remains-held", "PF", "both", dict(before=("none", "both"), now=("none", "both"))),
        ("renewed", "PFF", "status", dict(before=("none", "status"))),
        ("renewed-clear", "PPP", "status", dict(before=("none", "status"))),
    ]


def _examples():
    results = {}
    for run, (case, states, select, options) in enumerate(_cases(), 9451):
        samples = _samples(run, states)
        feed, host = _inputs(case, samples, select, **options)
        note = host["note"]
        if note["grant"] not in ("both", select) or note["confirmed"] != select:
            feed = b"unreadable"
        packet = _check(samples, feed, host)
        results[case] = dict(
            states=states, select=select, attention=packet["attention"], cause=packet["cause"]
        )
    return results


def _controls():
    """Swap genuine host records that all lead to the very same visible transition."""
    samples = _samples(9498, "PPFF")
    feed, host = _inputs("control", samples, "status")
    _, second = _inputs("control", samples, "status", previous=2)
    packet = _check(samples, feed, host)
    others = {
        "checkpoint": second,
        "reviewer": host | dict(reviewer="dev"),
        "version": host | dict(note=host["note"] | dict(version=2)),
    }
    rejected = []
    for name, other in others.items():
        if _check(samples, feed, other)["cause"] != packet["cause"]:
            raise ValueError("substitution changed the visible cause")
        try:
            review_cause.verify_review_cause(_wire(packet), feed, **other)
        except WireError:
            rejected.append(name)
        else:
            raise ValueError(f"accepted swapped {name}")
    return rejected


def _score(rows, method):
    counts = Counter(exact=0, missed=0, wrong=0, extra=0, bytes=0)
    for row in rows:
        expected, actual = row["cause"], row["choices"][method]
        if actual == expected:
            counts["exact"] += 1
        elif actual is None:
            counts["missed"] += 1
        elif expected is None:
            counts["extra"] += 1
        else:
            counts["wrong"] += 1
        counts["bytes"] += row["sizes"][method]
    return counts


def benchmark(*, details=False):
    """Count a miss only when a real event goes completely unreported."""
    rows = list(_grid())
    report = dict(
        histories=len({row["states"] for row in rows}),
        reviews=len(rows),
        events=Counter((row["cause"] or {"kind": "none"})["kind"] for row in rows),
        attention=Counter(row["attention"] for row in rows),
        methods={k: _score(rows, k) for k in ("pair", "interval", "jobs", "checked")},
        pair_by_previous={
            f"r{i}": _score((r for r in rows if r["previous"] == i), "pair") for i in (1, 2, 3)
        },
        job_records=sum(r["job_records"] for r in rows),
        inferable_unselected=sum(r["inferable_unselected"] for r in rows),
        interval_extra_values=sum(r["interval_extra_values"] for r in rows),
        pair_extra_values=sum(r["pair_extra_values"] for r in rows),
        cases=_examples(),
        rejected=_controls(),
    )
    if details:
        report["details"] = rows
    return report


def measure(*, trials=5, smoke=False):
    """Time a complete verification including the independently pinned feed."""
    if type(trials) is not int or trials < 1:
        raise ValueError("expected positive trials")
    results = []
    for size in (4,) if smoke else (4, 64, 256):
        samples = _samples(9499, "F" * (size - 1) + "P")
        feed, host = _inputs("timing", samples, "status")
        expected = _check(samples, feed, host)
        wire = _wire(expected)
        times = []
        for _ in range(trials):
            start = perf_counter_ns()
            actual = review_cause.verify_review_cause(wire, feed, **host)
            times.append(perf_counter_ns() - start)
            if _wire(actual) != wire:
                raise ValueError("incorrect timed verification")
        results.append(
            dict(
                observations=size,
                feed_bytes=len(feed),
                packet_bytes=len(wire),
                elapsed_ns=times,
                median_ns=int(median(times)),
            )
        )
    return dict(python=platform.python_version(), trials=trials, warmups=1, results=results)
