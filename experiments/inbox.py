"""Compare a local reply inbox against full replay on the release workflow.

Run python -m experiments.inbox [--timing]. Race results count violations of
legal serial orders, so a different winning worker need not change the report.
"""

import argparse
import json
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Barrier
from time import perf_counter_ns

from premisewire import ReplyInbox, WireError, canonical, issue_reply, verify_reply

from .late import _BASE, _BEFORE, _append, _flights, _outages
from .network import _render


def _compare(path, reviewed, latest, missing=()):
    """Replay exactly the delayed and unavailable cases from experiments.late."""
    source, tip = _render(reviewed), _render(latest)
    box = ReplyInbox(path)
    box.publish(source, expected_revision=0)
    for node in _BASE:
        box.register(_BEFORE, source, node, request=node)
    if source != tip or missing:
        box.publish(tip, expected_revision=1, unavailable=missing)
    totals = Counter()
    for node in _BASE:
        wire = canonical(issue_reply(_BEFORE, source, node, request=node)).encode()
        full = verify_reply(
            wire,
            node,
            request=node,
            before=_BEFORE,
            reviewed=source,
            latest=tip,
            unavailable=missing,
        )
        result = box.deliver(wire, request=node)
        expected = "recorded" if full["current"] else full["state"]
        if result["delivery"] != full or result["outcome"] != expected:
            raise RuntimeError(f"compact delivery differs from full replay for {node} at {path}")
        totals[full["state"]] += 1
        if full["state"] == "stale" and full["same_action"]:
            totals["stale_same_action"] += 1
        if full["current"] and not full["same_snapshot"]:
            totals["current_changed_snapshot"] += 1
    return totals


# Handwritten outcomes for coord. Two parents share the same build evidence.
_REVIEW = _append(_BASE, {"build": (1, "built")})
_SOURCE = _render(_REVIEW)
_SCENARIOS = (
    ({"build": (3, "built")}, (), "stale", "refresh"),
    ({"build": (3, "!built")}, (), "stale", "withdraw"),
    ({"docs": (1,)}, (), "current", "refresh"),
    ({}, ("build",), "blocked", "request"),
)


def _run_workers(pool, order, deliver, publish):
    if order == "first":
        publish()
        return deliver(), deliver()
    if order == "between":
        one = deliver()
        publish()
        return one, deliver()
    if order == "last":
        results = deliver(), deliver()
        publish()
        return results

    start = Barrier(3, timeout=10)

    def worker(fn):
        start.wait()
        return fn()

    a, b, writer = [pool.submit(worker, fn) for fn in (deliver, deliver, publish)]
    writer.result()
    return a.result(), b.result()


def _observe(path):
    # Record the actual checkpoint inside each completion transaction. Return
    # values alone cannot detect a worker verifying before it acquired a lock.
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE observed(revision, context, completion);
            CREATE TRIGGER observe_completion AFTER UPDATE OF completion ON requests
                WHEN NEW.request = 'old'
                BEGIN
                    INSERT INTO observed
                    SELECT revision, context, NEW.completion FROM checkpoint;
                END;
        """)


def _audit(path, oracle, expected):
    with closing(sqlite3.connect(path)) as db:
        rows = list(db.execute("SELECT revision, context, completion FROM observed"))
    mismatches = len(rows) != int(expected is not None)
    violations = Counter(
        duplicate_completions=max(0, len(rows) - 1), stale_records=0, blocked_records=0
    )
    for revision, context, completion in rows:
        actual = oracle[revision]
        record = json.loads(completion)
        violations["stale_records"] += int(actual["state"] == "stale")
        violations["blocked_records"] += int(actual["state"] == "blocked")
        if (
            json.loads(context)["capture"]["fingerprint"] != actual["latest_snapshot"]
            or record != {"revision": revision, "delivery": actual}
            or record != expected
        ):
            mismatches = True
    violations["wrong_transaction"] = int(mismatches)
    return violations


def _race(path, pool, order, scenario):
    changes, missing, state, action = scenario
    tip = _render(_append(_REVIEW, changes))
    box = ReplyInbox(path)
    box.publish(_SOURCE, expected_revision=0)
    box.register(_BEFORE, _SOURCE, "coord", request="old")
    _observe(path)
    wire = canonical(issue_reply(_BEFORE, _SOURCE, "coord", request="old")).encode()

    def full(doc, absent=()):
        return verify_reply(
            wire,
            "coord",
            request="old",
            before=_BEFORE,
            reviewed=_SOURCE,
            latest=doc,
            unavailable=absent,
        )

    oracle = {1: full(_SOURCE), 2: full(tip, missing)}
    if oracle[2]["state"] != state or oracle[2]["required_action"] != action:
        raise RuntimeError("fixture no longer matches the handwritten answer")

    def publish():
        return ReplyInbox(path).publish(tip, expected_revision=1, unavailable=missing)

    def deliver():
        return ReplyInbox(path).deliver(wire, request="old")

    rows = _run_workers(pool, order, deliver, publish)
    revisions = [row["revision"] for row in rows]
    ordered = {"first": [2, 2], "between": [1, 2], "last": [1, 1]}
    if order in ordered and revisions != ordered[order]:
        raise RuntimeError("wrong revision for ordered schedule")
    # A revision 1 observation must have preceded publication. Otherwise only
    # the unrelated update can still permit the old reply at revision 2.
    earliest = min(revisions)
    eligible = earliest == 1 or state == "current"
    expected = {"revision": earliest, "delivery": oracle[earliest]} if eligible else None
    outcomes = Counter(row["outcome"] for row in rows)
    with closing(sqlite3.connect(path)) as db:
        if db.execute("SELECT 1 FROM requests WHERE request='old'").fetchone() is None:
            return Counter(trials=1, lost_requests=1)
    saved = ReplyInbox(path).status("old")
    totals = Counter(
        trials=1,
        unnecessary_retries=sum(
            oracle[row["revision"]]["current"] and row["outcome"] in ("stale", "blocked")
            for row in rows
        ),
        lost_requests=int(outcomes["recorded"] > 0 and saved["completion"] is None),
        wrong_outcomes=int(
            saved["state"] != ("completed" if eligible else "pending")
            or outcomes != ({"recorded": 1, "duplicate": 1} if eligible else {state: 2})
        ),
        wrong_checkpoint=int(
            saved["completion"] != expected
            or any(
                row["delivery"] != oracle[row["revision"]]
                or row["completion"] != expected
                or (row["outcome"] == "recorded" and row["revision"] != earliest)
                for row in rows
            )
        ),
    )

    # Reopen, restore the absent writer if needed, and deliver a new response
    # before trying the old response again. Neither ID can stand in for the other.
    reopened = ReplyInbox(path)
    if missing:
        reopened.publish(tip, expected_revision=2)
    reopened.register(_BEFORE, tip, "coord", request="new")
    new = issue_reply(_BEFORE, tip, "coord", request="new")
    try:
        reopened.deliver(wire, request="new")
    except WireError:
        pass
    else:
        raise RuntimeError("cross-request replay accepted")
    fresh = reopened.deliver(new, request="new")
    retry = deliver()
    expected_retry = "duplicate" if eligible else "recorded" if missing else "stale"
    if missing:
        oracle[3] = full(tip)
        if not eligible:
            expected = {"revision": 3, "delivery": oracle[3]}
    totals.update(_audit(path, oracle, expected))
    current = 3 if missing else 2
    fresh_check = verify_reply(
        new, "coord", request="new", before=_BEFORE, reviewed=tip, latest=tip
    )
    totals["wrong_reordered_retry"] = int(
        fresh["outcome"] != "recorded"
        or fresh["completion"] != {"revision": current, "delivery": fresh_check}
        or retry["outcome"] != expected_retry
        or retry["revision"] != current
        or retry["delivery"] != oracle[current]
        or retry["completion"] != expected
        or reopened.status("old")["completion"] != expected
        or reopened.status("new")["completion"] != fresh["completion"]
    )
    return totals


def _sample(path, notes):
    """Measure five targets sharing three distinct documents, one pending request each."""
    baseline = _append(_BASE, {"build": ("note",) * notes})
    reviewed = _append(baseline, {"build": (1, "built")})
    latest = _append(reviewed, {"build": ("note",)})
    before, source, tip = map(_render, (baseline, reviewed, latest))
    start = perf_counter_ns()
    wires = {
        f"r{i}": canonical(issue_reply(before, source, node, request=f"r{i}")).encode()
        for i, node in enumerate(_BASE)
    }
    issued = perf_counter_ns()
    # Give full replay the three source strings already in memory, shared by
    # every target, with no charge for persistence or recording a completion.
    targets = {f"r{i}": node for i, node in enumerate(_BASE)}
    setup = perf_counter_ns()
    box = ReplyInbox(path)
    box.publish(source, expected_revision=0)
    for request, node in targets.items():
        box.register(before, source, node, request=request)
    box.publish(tip, expected_revision=1)
    ready = perf_counter_ns()

    # Logical UTF-8 context sizes before recording anything. Exclude SQLite
    # pages, indexes, framing, incoming replies and any external audit history.
    sizes = {
        "shared_sources": sum(len(doc.encode()) for doc in (before, source, tip)),
        "request_map": len(canonical(targets).encode()),
    }
    with closing(sqlite3.connect(path)) as db:
        for table in ("checkpoint", "requests"):
            rows = db.execute(f"SELECT context FROM {table}")
            sizes[table] = sum(len(context.encode()) for (context,) in rows)

    then = perf_counter_ns()
    full = [
        verify_reply(wires[r], n, request=r, before=before, reviewed=source, latest=tip)
        for r, n in targets.items()
    ]
    replayed = perf_counter_ns()
    first = [box.deliver(w, request=r) for r, w in wires.items()]
    recorded = perf_counter_ns()
    repeat = [box.deliver(w, request=r) for r, w in wires.items()]
    end = perf_counter_ns()
    for results, expected in ((first, "recorded"), (repeat, "duplicate")):
        if [r["delivery"] for r in results] != full or any(
            r["outcome"] != expected for r in results
        ):
            raise RuntimeError("cost comparison used different decisions")
    return sizes, {
        "common_issue": issued - start,
        "full_setup": setup - issued,
        "compact_setup": ready - setup,
        "full_verify": replayed - then,
        "compact_record": recorded - replayed,
        "compact_duplicate": end - recorded,
    }


def benchmark(*, timing=False, rounds=10):
    with TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=3) as pool:
        root = Path(tmp)
        late, outage, ordered, simultaneous = (Counter() for _ in range(4))
        for i, (reviewed, latest) in enumerate(_flights()):
            late.update(_compare(root / f"late{i}", reviewed, latest))
        for i, (reviewed, missing, _) in enumerate(_outages()):
            outage.update(_compare(root / f"outage{i}", reviewed, reviewed, missing))
        for i, case in enumerate(_SCENARIOS):
            for order in ("first", "between", "last"):
                ordered.update(_race(root / f"{order}{i}", pool, order, case))
            for j in range(rounds):
                simultaneous.update(_race(root / f"race{i}-{j}", pool, "together", case))

        cost = {}
        for notes in (0, 256):
            times = []
            for j in range(9 if timing else 1):
                sizes, durations = _sample(root / f"cost{notes}-{j}", notes)
                times.append(durations)
            row = {"bytes": sizes}
            if timing:
                row["median_us_per_batch"] = {
                    k: round(median(t[k] for t in times) / 1000, 2) for k in durations
                }
            cost[str(notes)] = row
        return dict(late=late, outage=outage, ordered=ordered, simultaneous=simultaneous, cost=cost)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timing", action="store_true", help="include medians of nine batches")
    parser.add_argument("--rounds", type=int, default=10, help="barrier races per scenario")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("rounds must be positive")
    print(canonical(benchmark(timing=args.timing, rounds=args.rounds)))
