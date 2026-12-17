"""Compare a shared history check with individual reviews and job-derived decisions."""

import gc
import platform
import tracemalloc
from collections import Counter, defaultdict
from itertools import permutations
from statistics import median
from time import perf_counter_ns

from premisewire import WireError, canonical, recheck
from premisewire.github import capture_run
from premisewire.observer import build_feed

from ..recheck import _control, _observation
from ..routing.corpus import questions


def _head(case, samples, revision):
    prefix = build_feed(case_id=case, samples=samples[:revision])
    return dict(
        case=case,
        revision=revision,
        digest=prefix["digest"],
        fingerprint=samples[revision - 1]["fingerprint"],
    )


def _reference(samples, note):
    """Job calculation on trusted fixtures. Do not rely on a reader's decision."""
    select, grant, confirmed = note["select"], note["grant"], note["confirmed"]
    rows = []
    if grant in (select, "both") and confirmed == select:
        start = note["opening"]["revision"] - 1
        base = next(s for s in samples[: start + 1] if s and s["fingerprint"] == note["baseline"])
        rows = [_observation(base, s) for s in samples[start:]]
    decision = _control("jobs", rows, select, grant, confirmed)
    return dict(id=note["id"], **decision)


def _individual(wire, host, notes):
    answers = []
    for note in notes:
        options = note.copy()
        key = options.pop("id")
        decision = recheck.assess_review(wire, **host, **options)
        answers.append(dict(id=key, **decision))
    return answers


def _match(actual, expected):
    if actual != expected:
        raise ValueError("review decisions differ from the job reference or input order")


def _controls():
    """One bad final row must invalidate the queue, even after a valid first row."""
    a, b, c, d = _history(4)
    case = "controls"
    samples = [a, b, c]
    feed = build_feed(case_id=case, samples=samples)
    normal = dict(
        id="first",
        opening=_head(case, samples, 1),
        baseline=a["fingerprint"],
        grant="both",
        select="both",
        confirmed="both",
    )
    # Same opening revision and fingerprint, different intervening observation.
    fork = _head(case, [a, None, c], 3)
    bad = {
        "duplicate_id": dict(id="first"),
        "bad_grant": dict(grant="all"),
        "opening_ahead": dict(opening=_head(case, [*samples, d], 4)),
        "conflicting_prefix": dict(opening=fork),
        "later_baseline": dict(baseline=b["fingerprint"]),
    }
    valid = [normal, normal | dict(id="last")]
    _match(
        recheck.assess_reviews(feed, case_id=case, expected=feed["digest"], notes=valid),
        [_reference(samples, note) for note in valid],
    )
    rejected = []
    for name, change in bad.items():
        try:
            recheck.assess_reviews(
                feed,
                case_id=case,
                expected=feed["digest"],
                notes=[normal, normal | dict(id="last") | change],
            )
        except WireError:
            rejected.append(name)
        else:
            raise ValueError(f"unexpected acceptance of {name}")
    return rejected


def _exercise(case, samples, notes, scores):
    target = build_feed(case_id=case, samples=samples)
    host = dict(case_id=case, expected=target["digest"])
    wire = canonical(target).encode()
    truth = [_reference(samples, note) for note in notes]
    _match(_individual(wire, host, notes), truth)
    for order in permutations(range(len(notes))):
        actual = recheck.assess_reviews(wire, **host, notes=[notes[i] for i in order])
        _match(actual, [truth[i] for i in order])
        scores["orders"] += 1

    # Change access for one note at a time. Every neighbour must retain
    # its original decision, including those previously denied access.
    for i, note in enumerate(notes):
        for change in [dict(grant="none"), dict(grant="both", confirmed=note["select"])]:
            if (note | change) == note:
                continue
            altered = notes.copy()
            altered[i] = note | change
            expected = truth.copy()
            expected[i] = _reference(samples, altered[i])
            _match(recheck.assess_reviews(wire, **host, notes=altered), expected)
            scores["access_changes"] += 1
            scores["unaffected_neighbours"] += len(notes) - 1

    # Withhold every permission. Neither reader should need a usable feed.
    blocked = [note | dict(grant="none") for note in notes]
    denied = [dict(id=note["id"], action="deny", reason="denied", changed=[]) for note in notes]
    _match(recheck.assess_reviews(b"unreadable", **host, notes=blocked), denied)
    _match(_individual(b"unreadable", host, blocked), denied)
    scores["fully_denied"] += 1
    return truth


def benchmark(*, details=False):
    """Count each original note once, with perturbations reported separately."""
    groups = defaultdict(list)
    histories = {}
    for q in questions():
        histories[q.group] = q.samples
        groups[q.group].append(
            dict(
                id="note-" + q.key,
                opening=_head(q.group, q.samples, q.opening),
                baseline=q.samples[q.baseline - 1]["fingerprint"],
                select=q.select,
                grant=q.grant,
                confirmed=q.confirmed,
            )
        )
    actions, reasons, controls = Counter(), Counter(), Counter()
    records = {}
    for case, notes in groups.items():
        rows = _exercise(case, histories[case], notes, controls)
        actions.update(r["action"] for r in rows)
        reasons.update(r["reason"] for r in rows)
        if details:
            records[case] = dict(observations=len(histories[case]), notes=notes, decisions=rows)
    result = dict(
        queues=len(groups),
        notes=sum(actions.values()),
        actions=actions,
        reasons=reasons,
        checks=controls,
        rejected=_controls(),
    )
    if details:
        result["details"] = records
    return result


def _history(length):
    """Four required jobs on each passing attempt, with fresh job IDs."""
    names = ["Build", "Test", "Package", "Smoke"]
    rows = []
    for i in range(1, length + 1):
        raw = dict(
            databaseId=1001,
            workflowDatabaseId=103,
            attempt=i,
            headSha="a" * 40,
            url=f"https://github.com/example/release/actions/runs/1001/attempts/{i}",
            jobs=[
                dict(databaseId=4 * i + n, name=name, status="completed", conclusion="success")
                for n, name in enumerate(names)
            ],
            status="completed",
            conclusion="success",
        )
        rows.append(capture_run(raw, raw["headSha"], names))
    return rows


def _notes(samples, count, mixed):
    heads = {}
    notes = []
    for i in range(count):
        revision = 1 + (i * 7) % (len(samples) - 1)
        base = revision if i % 2 == 0 else 1
        select = ("both", "status", "receipt")[i % 3]
        if revision not in heads:
            heads[revision] = _head("desk", samples, revision)
        notes.append(
            dict(
                id=f"note-{i}",
                opening=heads[revision],
                baseline=samples[base - 1]["fingerprint"],
                select=select,
                grant="none" if mixed and i % 4 == 0 else select,
                confirmed=None if mixed and i % 4 == 1 else select,
            )
        )
    return notes


def _measure(samples, count, mixed, trials):
    target = build_feed(case_id="desk", samples=samples)
    wire = canonical(target).encode()
    host = dict(case_id="desk", expected=target["digest"])
    notes = _notes(samples, count, mixed)
    truth = [_reference(samples, note) for note in notes]
    methods = {
        "individual": lambda: _individual(wire, host, notes),
        "batch": lambda: recheck.assess_reviews(wire, **host, notes=notes),
    }
    for run in methods.values():
        _match(run(), truth)
    times = {key: [] for key in methods}
    for i in range(trials):
        for key in reversed(methods) if i % 2 else methods:
            start = perf_counter_ns()
            result = methods[key]()
            times[key].append(perf_counter_ns() - start)
            _match(result, truth)
            del result
    scores = {}
    for key, run in methods.items():
        gc.collect()
        tracemalloc.start()
        try:
            result = run()
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        _match(result, truth)
        del result
        scores[key] = dict(
            elapsed_ns=times[key],
            median_ns=int(median(times[key])),
            peak_bytes=peak,
        )
    return dict(
        observations=len(samples),
        notes=count,
        mixed=mixed,
        feed_bytes=len(wire),
        reasons=Counter(row["reason"] for row in truth),
        **scores,
    )


def measure(*, trials=3, smoke=False):
    """Measure independent calls on in-memory feed bytes. Trace allocation peaks separately."""
    if type(trials) is not int or trials < 1:
        raise ValueError("trials must be a positive integer")
    if tracemalloc.is_tracing():
        raise ValueError("run measurements without an existing allocation tracer")
    results = []
    sizes = (1, 4) if smoke else (1, 16, 64)
    for length in (4,) if smoke else (4, 64, 256):
        samples = _history(length)
        for count in sizes:
            results.append(_measure(samples, count, False, trials))
        results.append(_measure(samples, sizes[1], True, trials))
    return dict(
        python=platform.python_version(),
        smoke=smoke,
        trials=trials,
        warmups=1,
        workload="passing reruns with four new job IDs per attempt",
        timing="wall time in ns per full queue, alternating method order",
        memory="peak Python allocation in bytes on a separate traced run",
        results=results,
    )
