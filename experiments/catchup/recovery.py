"""Recover a missed sequence after process loss on either side of SQLite COMMIT.

Node supplies the individual stamps. The Python receiver catches up in one write.
Only the isolated worker uses the private commit hook and abrupt process exits.
"""

import sqlite3
import subprocess
import sys
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire
from premisewire import WireError, canonical
from premisewire.decision_table import offer_table
from premisewire.ledger import ReviewLedger
from premisewire.observer import build_feed

from ..ledger.restart import node_stamps
from ..ledger.scenarios import answers, histories
from .scenarios import batch

_WORKER = """
import os, sys
sys.path.insert(0, sys.argv[1])
from premisewire import ledger
from premisewire.protocol import decode

job = decode(sys.stdin.buffer.read())
commit = ledger._commit

def stop(db):
    if not db.in_transaction or db.total_changes != 1:
        raise RuntimeError("expected exactly one pending write")
    body, = db.execute("SELECT body FROM review_ledgers").fetchone()
    if decode(body)["epoch"] != job["host"]["approval"]["epoch"]:
        raise RuntimeError("attempted to publish an intermediate decision")
    if job["phase"] == "before":
        os._exit(71)
    commit(db)
    if job["phase"] == "after" and not db.in_transaction:
        os._exit(72)
    raise RuntimeError("missed the selected commit boundary")

ledger._commit = stop
ledger.ReviewLedger("desk.db").catch_up(
    lambda: job["host"], lambda: job["feed"],
    lambda pin: job["files"][pin].encode("ascii"), lambda: bytes.fromhex(job["stamps"])
)
"""


def _timeline():
    # Give the failed attempt its own decision. The next step uses a longer evidence prefix.
    steps = next(h.steps for h in histories() if h.key == "b1-recovered1")
    failure = steps[1]
    feed = build_feed(case_id=failure.feed["case"], samples=failure.feed["samples"][:3])
    approval = dict(failure.host["approval"], expected=feed["digest"])
    stamp = offer_table(lambda: approval, lambda: feed, failure.tables.__getitem__)
    failure = replace(
        failure,
        feed=feed,
        host=dict(failure.host, approval=approval),
        stamp=stamp,
        answers=answers(dict(current="no", continuous="no", citation="no"), failure.version),
    )
    recovered = replace(steps[2], host=dict(steps[2].host, previous=stamp.hex()))
    steps = (steps[0], failure, recovered, *steps[3:])
    offers = [dict(approval=s.host["approval"], feed=s.feed) for s in steps]
    issued = node_stamps(offers, failure.tables)
    if issued != [s.stamp for s in steps]:
        raise ValueError("Node and Python stamps differ")
    return tuple(replace(s, stamp=v) for s, v in zip(steps, issued, strict=True))


def _interrupt(directory, delivery, phase):
    job = dict(
        phase=phase,
        host=delivery.host,
        feed=delivery.feed,
        files={k: v.decode("ascii") for k, v in delivery.tables.items()},
        stamps=delivery.stamp.hex(),
    )
    library = Path(premisewire.__file__).resolve().parents[1]
    child = subprocess.run(
        [sys.executable, "-BIS", "-c", _WORKER, str(library)],
        cwd=directory,
        input=canonical(job).encode(),
        stdout=subprocess.PIPE,
        timeout=30,
    )
    if child.returncode != {"before": 71, "after": 72}[phase] or child.stdout:
        raise RuntimeError("worker did not stop silently at the selected commit boundary")


def _row(path):
    # Independent test inspection before any retry can repair or obscure a partial write.
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        (row,) = db.execute("SELECT reviewer, case_id, body, checksum FROM review_ledgers")
    return row


def _ticket(report, name):
    return next(row["ticket"] for row in report["pending"] if row["id"] == name)


def _seed(path, steps):
    desk = ReviewLedger(path)
    desk.enroll(*steps[0].args())
    if len(steps) == 2:
        args = steps[1].args()
        result = desk.advance(*args)
        desk.acknowledge("citation", _ticket(result, "citation"), *args)
    return desk


def _retry(path, delivery, expected):
    receiver = ReviewLedger(path)
    host = delivery.host

    def withdraw():
        nonlocal host
        host = {"grant": "none"}
        return delivery.stamp

    _, feed, table, _ = delivery.args()
    denied = receiver.catch_up(lambda: host, feed, table, withdraw)
    if denied != {"action": "deny"} or host["grant"] != "none" or _row(path) != expected:
        raise ValueError("interrupted retry exposed or modified the queue")
    return receiver.catch_up(*delivery.args())


def _window(steps, start):
    delivery = batch(steps[start - 1 :])
    final = steps[-1].args()
    retries = []
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        reference = root / "expected.db"
        online = _seed(reference, steps[:start])
        seed = _row(reference)
        for step in steps[start:]:
            expected = online.advance(*step.args())
            if step.host["approval"]["epoch"] == 3:
                stale = _ticket(expected, "release")
        complete = _row(reference)
        for phase in ("before", "after"):
            directory = root / phase
            directory.mkdir()
            path = directory / "desk.db"
            receiver = _seed(path, steps[:start])
            _interrupt(directory, delivery, phase)
            prior = seed if phase == "before" else complete
            if _row(path) != prior:
                raise ValueError("interruption left a partial or incorrect queue")
            result = _retry(path, delivery, prior)
            action = "advanced" if phase == "before" else "duplicate"
            if result != dict(expected, action=action) or _row(path) != complete:
                raise ValueError("recovery differs from sequential delivery")
            retries.append(result["action"])
            try:
                receiver.acknowledge("release", stale, *final)
            except WireError as error:
                if str(error) != "stale or mismatched review acknowledgment":
                    raise
            else:
                raise ValueError("accepted a ticket for an intermediate decision")
            if _row(path) != complete:
                raise ValueError("an expired ticket modified the current review")
            done = receiver.acknowledge("release", _ticket(result, "release"), *final)
            kept = [item for item in expected["pending"] if item["id"] != "release"]
            if done != dict(expected, pending=kept, action="acknowledged"):
                raise ValueError("wrong review acknowledged after recovery")
            if receiver.catch_up(*delivery.args()) != dict(done, action="duplicate"):
                raise ValueError("duplicate batch undid the acknowledgment")
            if receiver.pending(*final) != dict(done, action="pending"):
                raise ValueError("retry diverged from stored review")
        release = next(r for r in expected["pending"] if r["id"] == "release")
        return dict(
            start=start,
            end=len(steps),
            retries=retries,
            release=release["changes"][0],
            updates=release["updates"],
            remaining=[r["id"] for r in kept],
        )


def replay():
    steps = _timeline()
    windows = [_window(steps[:4], 1), _window(steps, 2)]
    exits = sum(len(w["retries"]) for w in windows)
    return dict(
        node_stamps=len(steps),
        windows=windows,
        process_exits=exits,
        recovery_denials=exits,
        stale_rejections=exits,
    )


if __name__ == "__main__":
    print(canonical(replay()))
