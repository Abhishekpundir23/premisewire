"""Compare two local stores under fixed interruptions and corrections.

Run python -m experiments.handoff [--details]. One recipient completion is
one effect. No transport, external service or wall clock is involved.
"""

import argparse
import json
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from premisewire import ReplyInbox, canonical, issue_reply

from .inbox import _REVIEW, _SOURCE
from .late import _BEFORE, _append
from .network import _SCOPE, _active_ids, _render

_ID = "review-1"
_REPLY = issue_reply(_BEFORE, _SOURCE, "coord", request=_ID)
_HEADS = {
    "ready": (_REVIEW, ()),
    "loss": (_append(_REVIEW, {"build": (3, "!built")}), ()),
    "renew": (_append(_REVIEW, {"build": (3, "built")}), ()),
    "unrelated": (_append(_REVIEW, {"docs": (1,)}), ()),
    "outage": (_REVIEW, ("build",)),
}
_METHODS = ("direct", "blind_retry", "idempotent_retry", "receiver_check", "both_checks", "handoff")

# Each script starts after the sender's decision commits. A restart discards
# all packets in memory. The handwritten flag says whether an effect is due
# by the end, including an effect already committed before a correction.
_CASES = {
    "clean": (True, "send receive ack"),
    "before_send": (True, "restart"),
    "recipient_rollback": (True, "send abort_receive restart"),
    "dropped_ack": (True, "send receive restart"),
    "sender_rollback": (True, "send receive abort_ack restart"),
    "lost_packet_racing_retries": (True, "send race"),
    "loss_queued": (False, "loss send receive ack"),
    "loss_in_flight": (False, "send loss receive ack restart"),
    "loss_after_commit": (True, "send receive loss restart"),
    "same_action_queued": (False, "renew send receive ack"),
    "unrelated": (True, "unrelated send receive ack"),
    "outage_queued": (True, "outage send receive ack ready restart"),
    "outage_in_flight": (True, "send outage receive ack ready restart"),
}
# A deliberately different premise. Neither the packet nor the recipient can
# know about an update published only to the sender after the packet left.
_LAG = {"recipient_behind": (False, "send loss receive ack catchup")}


class _Cut(Exception):
    """Simulate interruption at the transaction boundary."""


class _Interrupted(ReplyInbox):
    @contextmanager
    def _transaction(self, **kwargs):
        with super()._transaction(**kwargs) as db:
            yield db
            if db.total_changes:
                raise _Cut


def _wire(value):
    return None if value is None else canonical(value).encode()


class _Pair:
    def __init__(self, path):
        path.mkdir()
        self.sender = path / "sender.db"
        self.recipient = path / "recipient.db"

    def writes(self):
        with closing(sqlite3.connect(self.recipient)) as db:
            return db.execute("SELECT count(*) FROM effects").fetchone()[0]


class _Handoff(_Pair):
    def __init__(self, path):
        super().__init__(path)
        self.publish("ready")
        sender = ReplyInbox(self.sender)
        sender.register(_BEFORE, _SOURCE, "coord", request=_ID, notify="desk")
        ReplyInbox(self.recipient).register(_BEFORE, _SOURCE, "coord", request=_ID, receive="desk")
        with closing(sqlite3.connect(self.recipient)) as db:
            db.executescript("""
                CREATE TABLE effects(request TEXT);
                CREATE TRIGGER observe AFTER UPDATE OF completion ON requests
                WHEN NEW.completion IS NOT NULL
                BEGIN
                    INSERT INTO effects VALUES (NEW.request);
                END;
            """)
        sender.deliver(_REPLY, request=_ID)

    def publish(self, stage, *, lag=False):
        logs, absent = _HEADS[stage]
        for path in (self.sender,) if lag else (self.sender, self.recipient):
            box = ReplyInbox(path)
            revision = box.checkpoint()["revision"] if path.exists() else 0
            box.publish(_render(logs), unavailable=absent, expected_revision=revision)

    def pending(self):
        rows = ReplyInbox(self.sender).outbox()["requests"]
        return any(r["request"] == _ID and r["destination"] == "desk" for r in rows)

    def prepare(self):
        result = ReplyInbox(self.sender).prepare_notice(_ID)
        return _wire(result["notice"])

    def receive(self, packet, *, abort=False):
        box = (_Interrupted if abort else ReplyInbox)(self.recipient)
        return _wire(box.receive_notice(packet, request=_ID)["ack"])

    def confirm(self, ack, *, abort=False):
        box = (_Interrupted if abort else ReplyInbox)(self.sender)
        box.acknowledge(ack, request=_ID)

    def lookup(self):
        return _wire(ReplyInbox(self.recipient).notice_ack(_ID))


def _current(db):
    # Conventional control for this fixed release workflow. Trusted histories
    # only append, so active event IDs suffice for the known ancestor set.
    logs, missing = json.loads(db.execute("SELECT data FROM head").fetchone()[0])
    return all(
        node not in missing and _active_ids(logs[node]) == _active_ids(_REVIEW[node])
        for node in _SCOPE["coord"]
    )


class _Control(_Pair):
    """One ordinary SQL queue, with selectable retry, unique key and rechecks."""

    def __init__(self, path, method):
        super().__init__(path)
        self.method = method
        for file in (self.sender, self.recipient):
            with closing(sqlite3.connect(file)) as db:
                db.execute("CREATE TABLE head(data TEXT)")
        self.publish("ready")
        with closing(sqlite3.connect(self.sender)) as db, db:
            db.execute("CREATE TABLE queue(request TEXT PRIMARY KEY, packet BLOB, ack INTEGER)")
            db.execute("INSERT INTO queue VALUES (?, ?, 0)", (_ID, _wire(_REPLY)))
        with closing(sqlite3.connect(self.recipient)) as db:
            db.execute("CREATE TABLE effects(request TEXT)")
            if method not in ("direct", "blind_retry"):
                db.execute("CREATE UNIQUE INDEX once_per_request ON effects(request)")

    def publish(self, stage, *, lag=False):
        for file in (self.sender,) if lag else (self.sender, self.recipient):
            with closing(sqlite3.connect(file)) as db, db:
                db.execute("DELETE FROM head")
                db.execute("INSERT INTO head VALUES (?)", (canonical(_HEADS[stage]),))

    def pending(self):
        with closing(sqlite3.connect(self.sender)) as db:
            return db.execute("SELECT ack FROM queue").fetchone()[0] == 0

    def prepare(self):
        with closing(sqlite3.connect(self.sender)) as db, db:
            db.execute("BEGIN")
            if self.method == "both_checks" and not _current(db):
                return None
            return db.execute("SELECT packet FROM queue").fetchone()[0]

    def receive(self, packet, *, abort=False):
        request = json.loads(packet)["request"]
        with closing(sqlite3.connect(self.recipient)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if self.method in ("receiver_check", "both_checks") and not _current(db):
                return self._lookup(db)
            db.execute("INSERT OR IGNORE INTO effects VALUES (?)", (request,))
            if abort:
                raise _Cut
            return _wire(request)

    def confirm(self, ack, *, abort=False):
        with closing(sqlite3.connect(self.sender)) as db, db:
            db.execute("UPDATE queue SET ack=1 WHERE request=?", (json.loads(ack),))
            if abort:
                raise _Cut

    @staticmethod
    def _lookup(db):
        row = db.execute("SELECT request FROM effects WHERE request=?", (_ID,)).fetchone()
        return _wire(row[0]) if row else None

    def lookup(self):
        with closing(sqlite3.connect(self.recipient)) as db:
            return self._lookup(db)


def _interrupt(fn, payload):
    try:
        fn(payload, abort=True)
    except _Cut:
        return
    raise RuntimeError("interruption did not reach the write boundary")


def _race(pair):
    # Two retry workers picked up the same unconfirmed item before either
    # received an acknowledgement. Keep the number of emitted packets fixed.
    start = Barrier(2, timeout=10)

    def receive():
        packet = pair.prepare()
        start.wait()
        return pair.receive(packet)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(receive) for _ in range(2)]
        return [future.result() for future in results]


def _trial(path, method, eligible, script, *, lag=False):
    pair = _Handoff(path) if method == "handoff" else _Control(path, method)
    stage = "ready"
    packet = ack = None
    counts = Counter(
        notices=0,
        stale_notices=0,
        lost_support_notices=0,
        blocked_notices=0,
        writes=0,
        stale_writes=0,
        lost_support_writes=0,
        blocked_writes=0,
        reconciled=0,
    )

    def count(kind, n):
        counts[kind] += n
        if stage in ("loss", "renew"):
            counts[f"stale_{kind}"] += n
        if stage == "loss":
            counts[f"lost_support_{kind}"] += n
        if stage == "outage":
            counts[f"blocked_{kind}"] += n

    for event in script.split():
        if event in _HEADS:
            stage = event
            pair.publish(stage, lag=lag)
        elif event == "catchup":
            pair.publish(stage)
            if pair.lookup() is None:
                raise RuntimeError("late correction hid an earlier recipient completion")
        elif event == "send":
            packet = pair.prepare()
            count("notices", int(packet is not None))
        elif event == "receive":
            ack = None if packet is None else pair.receive(packet)
        elif event == "ack":
            if ack is not None:
                pair.confirm(ack)
        elif event == "abort_receive":
            _interrupt(pair.receive, packet)
        elif event == "abort_ack":
            _interrupt(pair.confirm, ack)
        elif event in ("restart", "race"):
            packet = ack = None
            if method == "direct" or not pair.pending():
                continue
            if event == "race":
                count("notices", 2)
                replies = _race(pair)
            elif (packet := pair.prepare()) is not None:
                count("notices", 1)
                replies = [pair.receive(packet)]
            else:
                # A known correction or outage prevents a new transmission.
                # Check for a historical effect without repeating it.
                replies = [pair.lookup()]
                counts["reconciled"] += int(replies[0] is not None)
            for reply in replies:
                if reply is not None:
                    pair.confirm(reply)
        else:
            raise ValueError(event)
        # Observe committed rows through a separate connection. Count a
        # delayed write at receipt, even if it was fresh when emitted.
        count("writes", pair.writes() - counts["writes"])

    current_writes = counts["writes"] - counts["stale_writes"] - counts["blocked_writes"]
    counts.update(
        duplicate_writes=max(0, counts["writes"] - 1),
        missing_writes=int(eligible and not counts["writes"]),
        missed_eligible=int(eligible and not current_writes),
        unconfirmed_writes=int(bool(counts["writes"]) and pair.pending()),
        confirmed_without_write=int(not counts["writes"] and not pair.pending()),
    )
    return counts


def _panel(root, cases, *, lag=False, details=False):
    totals = {method: Counter() for method in _METHODS}
    rows = {}
    for case, (eligible, script) in cases.items():
        rows[case] = {}
        for method in _METHODS:
            row = _trial(root / f"{case}-{method}", method, eligible, script, lag=lag)
            totals[method].update(row)
            rows[case][method] = row
    report = {"cases": len(cases), "eligible": sum(e for e, _ in cases.values()), "methods": totals}
    if details:
        report["details"] = rows
    return report


def benchmark(*, details=False):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        return {
            "synchronized": _panel(root, _CASES, details=details),
            "unpublished": _panel(root, _LAG, lag=True, details=details),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include per-scenario counts")
    print(canonical(benchmark(details=parser.parse_args().details)))
