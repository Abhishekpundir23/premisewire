"""Compare repeated verification, shared verification and trusted local calculations."""

import gc
import platform
import tracemalloc
from collections import Counter
from statistics import median
from time import perf_counter_ns
from unittest.mock import patch

from premisewire import WireError, recheck, review_cause
from premisewire.observer import build_feed

from ..recheck import _FIELDS, _control, _observation
from ..review_cause import _expected, _first, _inputs, _wire
from ..review_updates import _checkpoint, _samples

_STATES = "PPF-PFPFFPFF"
_SIZES = (1, 16, 64, 256)
_REVIEWERS = ("mira", "dev", "sam", "nia")


def _fixture():
    """Repeat a 16-row pattern under new public IDs, four reviewers per ID."""
    samples = _samples(9522, _STATES)
    case = "explanations"
    feed = build_feed(case_id=case, samples=samples)
    host = dict(case_id=case, expected=feed["digest"])

    def record(select, **options):
        _, item = _inputs(case, samples, select, **options)
        return item["note"]

    pattern = [
        # Same note and event for two reviewers. Their packets must remain distinct.
        record("status"),
        record("status"),
        record("both"),
        record("status", previous=3),
        record("receipt", opening=2, previous=4),
        record("both", opening=5, baseline=5, previous=5),
        record("receipt", opening=5, previous=5),
        record("receipt", opening=5, baseline=5, previous=6),
        record("status", opening=5, previous=6),
        record("status", opening=5, previous=7),
        record("status", previous=None, now=("none", "status")),
        record("status", previous=6, now=("none", "status")),
        record("both", previous=6, before=("none", "both")),
        record("receipt", previous=6, before=("none", "receipt"), now=("none", "receipt")),
        record("receipt", previous=6, now=("receipt", None)),
        record("receipt", opening=5, baseline=5, previous=5),
    ]
    reviews = []
    for index in range(max(_SIZES)):
        group, person = divmod(index, len(_REVIEWERS))
        note = dict(pattern[index % len(pattern)], id=f"note-{group}")
        seen = note["seen"]
        if seen:
            old = dict(note, grant=seen["grant"], confirmed=seen["confirmed"])
            note["seen"] = _checkpoint(old, seen["revision"], seen["digest"])
        reviews.append(dict(reviewer=_REVIEWERS[person], note=note))
    return samples, _wire(feed), host, reviews


def _allowed(note):
    select = note["select"]
    return note["grant"] in (select, "both") and note["confirmed"] == select


def _local(samples, reviews):
    """Compute events on trusted job records. No message, check of the feed or context hash."""
    projections = {}
    results = []
    for review in reviews:
        note = review["note"]
        select, grant, confirmed = note["select"], note["grant"], note["confirmed"]
        prior = note["seen"]
        opening = note["opening"]["revision"]
        allowed = _allowed(note)
        if allowed:
            # Share job calculations only for the same original baseline and selected fields.
            key = note["baseline"], select
            if key not in projections:
                first = next(s for s in samples[:opening] if s and s["fingerprint"] == key[0])
                projections[key] = [
                    {field: row[field] for field in _FIELDS[select]} if row else None
                    for row in (_observation(first, s) for s in samples)
                ]
            rows = projections[key]
            action = _control("jobs", rows[opening - 1 :], select, grant, confirmed)["action"]
            if action == "retain":
                results.append(("clear", None))
                continue
        if prior and (grant, confirmed) != (prior["grant"], prior["confirmed"]):
            event = dict(kind="access")
        elif not allowed:
            event = None if prior else dict(kind="withheld")
        else:
            start = prior["revision"] if prior else opening
            event = _first(rows[start - 1 :], start, _FIELDS[select])
        results.append(("new" if event else "open", event))
    return results


def _expected_rows(samples, host, reviews):
    return [_expected(samples, {**host, **item}) for item in reviews]


def _methods(samples, feed, host, reviews):
    truth = _expected_rows(samples, host, reviews)
    singles = [_wire(row) for row in truth]
    batch = _wire(truth)
    if _wire(review_cause.explain_reviews(feed, **host, reviews=reviews)) != batch:
        raise ValueError("sender disagrees with job records")

    def individual():
        return [
            review_cause.verify_review_cause(wire, feed, **host, **item)
            for wire, item in zip(singles, reviews, strict=True)
        ]

    def shared():
        return review_cause.verify_review_causes(batch, feed, **host, reviews=reviews)

    def local():
        return _local(samples, reviews)

    events = [(row["attention"], row["cause"]) for row in truth]
    return {
        "individual": (individual, truth, sum(map(len, singles))),
        "shared": (shared, truth, len(batch)),
        "local": (local, events, 0),
    }


def _match(actual, expected):
    if _wire(actual) != _wire(expected):
        raise ValueError("queue differs from job reference or requested order")


def _count(samples, feed, host, reviews):
    counts = {}
    for key, (call, expected, size) in _methods(samples, feed, host, reviews).items():
        # Record actual receiver checks. Keep instrumentation out of time and memory trials.
        with patch.object(recheck, "_checked", wraps=recheck._checked) as checked:
            result = call()
        _match(result, expected)
        counts[key] = dict(bytes=size, histories=checked.call_count, exact=len(result))
    return dict(notes=len(reviews), eligible=sum(_allowed(r["note"]) for r in reviews), **counts)


def _controls(samples, feed, host, reviews):
    """Use real packets from other host states even when the event stays the same."""
    packets = _expected_rows(samples, host, reviews)
    stale_feed = build_feed(case_id=host["case_id"], samples=samples[:-1])
    stale = _expected(samples[:-1], {**host, "expected": stale_feed["digest"], **reviews[-1]})
    if stale["cause"] != packets[-1]["cause"]:
        raise ValueError("expected the old publication to have the same visible event")
    revoked = dict(reviews[-1], note=dict(reviews[-1]["note"], grant="none", version=2))
    other = dict(reviews[-1], reviewer="lee")
    changed = [*reviews[:-1], revoked]
    new_packets = _expected_rows(samples, host, changed)
    _match(
        review_cause.verify_review_causes(_wire(new_packets), feed, **host, reviews=changed),
        new_packets,
    )
    _match(new_packets[:-1], packets[:-1])
    if new_packets[-1]["cause"] != {"kind": "access"}:
        raise ValueError("withdrawal did not affect the last cause")
    cases = {
        "missing": (packets[:-1], reviews),
        "repeated": ([*packets[:-1], packets[0]], reviews),
        "swapped_reviewers": ([packets[1], packets[0], *packets[2:]], reviews),
        "old_publication": ([*packets[:-1], stale], reviews),
        "withdrawn": (packets, changed),
        "reassigned": (packets, [*reviews[:-1], other]),
    }
    rejected = []
    for name, (sent, expected) in cases.items():
        try:
            review_cause.verify_review_causes(_wire(sent), feed, **host, reviews=expected)
        except WireError:
            rejected.append(name)
        else:
            raise ValueError(f"returned a result for {name}")
    return rejected


def benchmark(*, details=False):
    """Check nested prefixes. Report the largest workload separately to avoid double counting."""
    samples, feed, host, reviews = _fixture()
    queues = [_count(samples, feed, host, reviews[:size]) for size in _SIZES]
    packets = _expected_rows(samples, host, reviews)
    blocked = [item for item in reviews if not _allowed(item["note"])]
    result = dict(
        history=_STATES,
        feed_bytes=len(feed),
        queues=queues,
        withheld=_count(None, b"unreadable", host, blocked),
        rejected=_controls(samples, feed, host, reviews),
        attention=Counter(row["attention"] for row in packets),
        events=Counter((row["cause"] or {"kind": "none"})["kind"] for row in packets),
    )
    if details:
        result["details"] = [
            dict(**item, packet=p) for item, p in zip(reviews, packets, strict=True)
        ]
    return result


def _measure(methods, trials):
    times = {key: [] for key in methods}
    for call, expected, _ in methods.values():
        _match(call(), expected)
    order = list(methods)
    for _ in range(trials):
        for key in order:
            call, expected, _ = methods[key]
            start = perf_counter_ns()
            result = call()
            times[key].append(perf_counter_ns() - start)
            _match(result, expected)
            del result
        order = order[1:] + order[:1]
    scores = {}
    for key, (call, expected, _) in methods.items():
        gc.collect()
        tracemalloc.start()
        try:
            result = call()
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        _match(result, expected)
        del result
        scores[key] = dict(
            elapsed_ns=times[key], median_ns=int(median(times[key])), peak_bytes=peak
        )
    return scores


def measure(*, trials=3, smoke=False):
    """Measure receiver wall time and peak Python allocations in separate passes."""
    if type(trials) is not int or trials < 1:
        raise ValueError("expected a positive number of trials")
    if tracemalloc.is_tracing():
        raise ValueError("measure without an existing allocation tracer")
    samples, feed, host, reviews = _fixture()
    results = []
    for count in (1,) if smoke else _SIZES:
        methods = _methods(samples, feed, host, reviews[:count])
        results.append(dict(notes=count, **_measure(methods, trials)))
    return dict(
        python=platform.python_version(),
        trials=trials,
        warmups=1,
        history=_STATES,
        feed_bytes=len(feed),
        results=results,
    )
