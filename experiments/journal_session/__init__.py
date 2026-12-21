"""Check a tool hire desk's durable decisions against an independent application key."""

import sqlite3
from contextlib import closing, nullcontext
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import Journal, JournalStore, Watch, canonical, parse, receipt

from ..journal.schedules import RECEIVER, reject, require
from ..visibility.reference import _change, findings

PLAN = "33106b690dad15a979f7b2792528dd7031822fbf3393cf98a15cbf8e8dd850c8"
HISTORIES = ("separate", "atomic", "gap")
GOALS = ("lend", "serviceable")
SOURCE = """wire 1 hire
source desk booked
source bench serviceable
source lead serviceable hold
rule loan lend <- booked & serviceable
rule pause !lend <- hold
desk:1 + booked "Booking confirmed"
bench:1 + serviceable "Inspected"
lead:1 + hold "Await handover"
lead:2 - lead:1 "Handover complete"
bench:2 - bench:1 "Wrong form"
bench:3 + serviceable "Correct form"
lead:3 + !serviceable "Report of a fault"
lead:4 - lead:3 "Fault concerned a different tool"
"""
# Hand-written expected verdicts and live evidence at each possible endpoint.
# Column one is the number of events. A replacement has no partial publication.
KEY = {
    2: ("supported", "supported", ("bench:1", "desk:1")),
    3: ("conflict", "supported", ("bench:1", "desk:1", "lead:1")),
    4: ("supported", "supported", ("bench:1", "desk:1")),
    6: ("supported", "supported", ("bench:3", "desk:1")),
    7: ("unknown", "conflict", ("bench:3", "desk:1", "lead:3")),
    8: ("supported", "supported", ("bench:3", "desk:1")),
}


def verify_plan():
    stamp = sha256(Path(__file__).with_name("PLAN.md").read_bytes()).hexdigest()
    require(stamp == PLAN, "the frozen session plan changed")


def fixtures(history):
    require(history in HISTORIES, "invalid schedule")
    policy, events = parse(SOURCE)
    bounds = []
    journals = []
    offset = 0
    for end in (1, 2, 3, 4, 6, 7, 8):
        if end == 3 and history != "separate":
            continue
        kind = "gap" if end == 4 and history == "gap" else "commit"
        bounds.append(dict(kind=kind, events=[e.id for e in events[offset:end]]))
        offset = end
        if end >= 2 and end != 3:
            journals.append(Journal(policy, RECEIVER, events[:end], boundaries=bounds))
    return policy, journals


def _row(end, goal):
    loan, inspection, ids = KEY[end]
    if goal == "lend":
        return dict(status=loan, facts=ids)
    return dict(status=inspection, facts=tuple(k for k in ids if k not in ("desk:1", "lead:1")))


def _check_watch(policy, prior, view, report):
    """Read expected states by event count at each source publication."""
    n = len(prior.events)
    steps = view.journal.boundaries[len(prior.boundaries) :]
    positions = [n]
    for step in steps:
        positions.append(positions[-1] + len(step["events"]))
    expected = [dict(**s, changes={}) for s in steps]
    gap = next((i for i, step in enumerate(steps, 1) if step["kind"] == "gap"), None)
    require(report["complete"] == (gap is None), "wrong coverage")
    for goal in GOALS:
        rows = [_row(i, goal) for i in positions]
        latest = view.receipt(goal)
        require(latest == receipt(policy, view.journal.events, goal), "wrong receipt")
        require(tuple(latest["facts"]) == rows[-1]["facts"], "wrong proof IDs")
        require(latest["status"] == rows[-1]["status"], "wrong verdict")
        answer = dict(
            before=rows[0]["status"],
            after=rows[-1]["status"],
            evidence_changed=rows[0]["facts"] != rows[-1]["facts"],
            findings=findings(rows, gap),
        )
        require(report["answers"][goal] == answer, "wrong findings")
        for record, (a, b) in zip(expected, pairwise(rows), strict=True):
            change = _change(a, b)
            if change != "none":
                record["changes"][goal] = dict(change=change, status=b["status"])
    require(expected == report["steps"], "wrong visible steps")


def check(actual, key):
    require(actual.pins == key.pins and actual.events == key.events, "wrong saved history")
    require(actual.boundaries == key.boundaries, "wrong publication boundaries")


def deliver(writer, start, end, cached):
    data = end.update(start.pin, cached=cached)
    options = dict(target=end.pin, cache=end.events if cached else None)
    saved = writer.apply(data, **options)
    check(saved, end)
    check(writer.apply(data, **options), end)
    reject(writer.apply, data[:-1], **options)
    return saved


def _stream(path, policy, journals, cached, persistent):
    start = journals[0]
    store = JournalStore(path, policy, RECEIVER)
    store.apply(start.update(), target=start.pin)
    reports = []
    view = Watch(start, GOALS)
    for phase in (journals[:-1], journals[-2:]):
        # Discard the live writer and the watch before the final correction.
        opening = phase[0]
        if opening is not start:
            store = JournalStore(path, policy, RECEIVER)
            view, replay = Watch.replay(store.read(), GOALS, since=start.pin, target=opening.pin)
            _check_watch(policy, start, view, replay)
        with store.session(target=opening.pin) if persistent else nullcontext(store) as writer:
            for prior, end in pairwise(phase):
                saved = deliver(writer, prior, end, cached)
                if persistent:
                    check(writer.journal, end)
                view, report = view.follow(saved, target=end.pin)
                _check_watch(policy, prior, view, report)
                reports.append(report)
        check(JournalStore(path, policy, RECEIVER, read_only=True).read(), phase[-1])
    return reports


def _peer(path, policy, start, one, other, cached, action):
    store = JournalStore(path, policy, RECEIVER)
    store.apply(start.update(), target=start.pin)
    peer = JournalStore(path, policy, RECEIVER)
    with store.session(target=start.pin) as writer:
        data = one.update(start.pin, cached=cached)
        options = dict(target=one.pin, cache=one.events if cached else None)
        if action == "edited":
            # Preserve the original header and the payload length.
            with closing(sqlite3.connect(path)) as db, db:
                (original,) = db.execute(
                    "SELECT payload FROM pw_publications WHERE ordinal=1"
                ).fetchone()
                changed = original.replace(b"confirmed", b"cancelled")
                require(changed != original, "missed the earlier publication")
                db.execute("UPDATE pw_publications SET payload=? WHERE ordinal=1", (changed,))
            reject(writer.apply, data, **options)
            reject(peer.read)
        elif action == "other":
            require(one.snapshot == other.snapshot and one.pin != other.pin, "expected fork")
            peer.apply(other.update(start.pin), target=other.pin)
            reject(writer.apply, data, **options)
            check(peer.read(), other)
        else:
            peer.apply(one.update(start.pin), target=one.pin)
            check(writer.apply(data, **options), one)
            check(writer.journal, one)
            check(peer.read(), one)


def trial(history, cached):
    policy, journals = fixtures(history)
    other = fixtures("atomic" if history == "separate" else "separate")[1][1]
    with TemporaryDirectory() as root:
        path = Path(root)
        full = _stream(path / "ordinary.db", policy, journals, cached, False)
        warm = _stream(path / "persistent.db", policy, journals, cached, True)
        require(full == warm, "durable reports disagree")
        for action in ("same", "other", "edited"):
            _peer(path / f"{action}.db", policy, journals[0], journals[1], other, cached, action)
    return dict(
        history=history,
        cached=cached,
        deliveries_per_method=len(full),
        held=full[0]["answers"]["lend"]["findings"]["conflict"],
        returned=full[0]["answers"]["lend"]["findings"]["returned"],
        proof_change=full[1]["answers"]["lend"]["findings"]["evidence_only"],
        disputed=full[2]["answers"]["lend"]["after"],
        restored=full[3]["answers"]["lend"]["after"],
        report_sha256=sha256(canonical(full).encode()).hexdigest(),
    )


def study():
    verify_plan()
    cases = [trial(h, c) for h in HISTORIES for c in (False, True)]
    return dict(plan=PLAN, cases=cases)
