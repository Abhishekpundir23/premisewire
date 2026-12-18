"""Reconcile one release review between independent producers and recipients.

Each role owns its own files. The spawned worker gets a pipe endpoint, no desk
paths. Both roles execute the same schedule. Only canonical payloads cross the
pipe, plus empty synchronization frames and the final measurement summary.
"""

import multiprocessing
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire import ReplyInbox, WireError, canonical
from premisewire.protocol import decode
from premisewire.review_exchange import (
    ReviewExchange,
    verify_exchange_receipt,
    withdraw_exchange_offer,
)
from premisewire.review_refs import review_values

from .. import handoff
from ..delivery import _GOLD, _SLOTS

_ROUTE = dict(case_id="reviewtool", reviewer="mira", sender="build", recipient="desk", task="job-7")
_REQUEST = "report-7"
_PHASES = ("send", "retry", "open", "reopen")
_ENCODINGS = ("json", "a2a")
_CHANNELS = ("offer", "probe", "confirmation", "receipt")
_HANDOFF = ("lost_reply", "both_updated", "sender_ahead", "updated_after_commit")


@dataclass(frozen=True)
class _Case:
    # Independent handwritten expectations. Each pair describes two successive
    # attempts. Agreement concerns the desks at return, even during a link outage.
    name: str
    receipts: str = "11"
    reads: str = "11"
    local: str = "11"
    agreement: str = "11"
    notice: str = ""


_CASES = (
    _Case("lost_reply"),
    _Case("old_first", "01"),
    _Case("old_last", "10"),
    _Case("replayed_confirmation", reads="01"),
    _Case("offline_once", "01"),
    _Case("offline_after_commit", reads="00"),
    _Case("source_revoked_before", "00", "00", agreement="00"),
    _Case("source_rerun_before", "00", "00", agreement="00"),
    _Case("receiver_rerun_before", "00", "00", "00", "00"),
    _Case("source_revoked_after", reads="00", agreement="00"),
    _Case("receiver_revoked_after", reads="00", local="00", agreement="00"),
    _Case("source_changed_during_accept", reads="00", agreement="00"),
    _Case("receiver_changed_during_accept", "00", "00", "00", "00"),
    _Case("source_changed_during_read", reads="10", agreement="00"),
    _Case("receiver_changed_during_read", reads="00", local="00", agreement="00"),
)


# Replay only the producer race cases. The approved messages and source event
# are unchanged. A second logical channel may overtake the confirmation.
_RACES = {
    "before_accept": _Case(
        "source_changed_during_accept", "00", "00", agreement="00", notice="early"
    ),
    "before_read": _Case("source_changed_during_read", reads="00", agreement="00", notice="early"),
    "after_read": _Case("source_changed_during_read", reads="10", agreement="00", notice="late"),
}


def _race(name, phase):
    return (name, phase) in (
        ("source_changed_during_accept", "send"),
        ("source_changed_during_read", "open"),
    )


def _require(ok, context):
    if not ok:
        raise ValueError(context)


def _wire(obj):
    return b"" if obj is None else canonical(obj).encode()


def _receive(pipe):
    if not pipe.poll(30):
        raise TimeoutError("peer did not reach the next scheduled step")
    return pipe.recv_bytes(16384)


class _Meter:
    """Count at the recipient. Also scan at the producer for its own private tickets."""

    def __init__(self, pipe, host):
        self.pipe = pipe
        self.sizes = Counter(dict.fromkeys(_CHANNELS, 0))
        self.messages = Counter(dict.fromkeys(_CHANNELS, 0))
        tickets = decode(host["pending"].read_bytes())
        self.markers = (
            [item["ticket"] for item in tickets]
            + [str(host["database"].parent), _REQUEST, *_ROUTE.values()]
            + ["brief", "audit", "status", "receipt_current", "supported", "false", "unverified"]
        )
        self.exposed = 0

    def _record(self, kind, raw):
        self.sizes[kind] += len(raw)
        self.messages[kind] += int(bool(raw))
        self.exposed += int(any(marker.encode() in raw for marker in self.markers))

    def send(self, kind, raw):
        self._record(kind, raw)
        self.pipe.send_bytes(raw)

    def receive(self, kind):
        raw = _receive(self.pipe)
        self._record(kind, raw)
        return raw


def _desk(root):
    host, notes = _write_case(root, "mira")
    inputs = {k: host[k] for k in ("feed", "packets", "pending", "expected")}
    return host, notes, dict(slots=_SLOTS, **inputs)


def _retire(meter, issuer, current, encoding):
    notice = withdraw_exchange_offer(current, encoding=encoding)
    meter.send("withdrawal", _wire(notice))
    ack = meter.receive("withdrawn")
    _require(
        issuer.verify_withdrawal(_REQUEST, current, ack, encoding=encoding), "wrong withdrawal"
    )


def _producer(pipe, root, case, encoding):
    name = case.name
    host, notes, inputs = _desk(root)
    meter = _Meter(pipe, host)
    issuer = ReviewExchange(host["database"], **_ROUTE)
    # Prepare the superseded order before the current order. The two messages
    # differ in real bound inputs. No random or malformed substitutes.
    offers = {}
    if name in ("old_first", "old_last"):
        old = issuer.offer(_REQUEST, encoding=encoding, **(inputs | dict(slots=_SLOTS[::-1])))
        offers["send" if name == "old_first" else "retry"] = old
    current = issuer.offer(_REQUEST, encoding=encoding, **inputs)
    saved = None
    verified = 0
    for phase in _PHASES:
        sending = phase in ("send", "retry")
        if (name, phase) in (("source_revoked_before", "send"), ("source_revoked_after", "retry")):
            _change("revoke", host, notes)
        if name == "source_rerun_before" and phase == "send":
            _change("publish", host, notes)
        if sending:
            meter.send("offer", _wire(offers.get(phase, current)))
        probe = meter.receive("probe")
        if probe:
            offline = (name == "offline_once" and phase == "send") or (
                name == "offline_after_commit" and phase != "send"
            )
            if offline:
                response = None
            elif name == "replayed_confirmation" and phase == "open":
                _require(saved is not None, "no earlier confirmation")
                response = saved
            else:
                try:
                    response = issuer.confirm(_REQUEST, probe, **inputs)
                except WireError:
                    response = None
                if phase == "send":
                    saved = response
            if _race(name, phase):
                _require(response is not None, "expected a live response before correction")
                _change("publish", host, notes)
                if case.notice == "early":
                    _retire(meter, issuer, current, encoding)
            meter.send("confirmation", _wire(response))
            if _race(name, phase) and case.notice == "late":
                _require(_receive(pipe) == b"", "expected a read-complete signal")
                _retire(meter, issuer, current, encoding)
        if sending:
            receipt = meter.receive("receipt")
            # The first return crosses the link but is discarded before the
            # sender records it. In old_last only the current offer can succeed.
            if receipt and (phase == "retry" or name == "old_last"):
                verified += int(verify_exchange_receipt(current, receipt, encoding=encoding))
    pipe.send_bytes(_wire(dict(verified=verified, sizes=dict(meter.sizes), exposed=meter.exposed)))


def _try(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except WireError:
        return None


def _arrivals(database, watch):
    """Watch for a repeated insert even when a replacement leaves one row."""
    with closing(sqlite3.connect(database)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='review_exchanges'").fetchone():
            return [], 0
        rows = db.execute("SELECT * FROM review_exchanges").fetchall()
        if watch and rows:
            db.executescript("""
                CREATE TABLE repeated(key TEXT);
                CREATE TRIGGER detect AFTER INSERT ON review_exchanges
                BEGIN INSERT INTO repeated VALUES(NEW.request); END;
            """)
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='repeated'").fetchone():
            return rows, db.execute("SELECT count(*) FROM repeated").fetchone()[0]
        return rows, 0


def _attempt(meter, case, phase, host, notes, inputs, encoding):
    name = case.name
    if name == "receiver_rerun_before" and phase == "send":
        _change("publish", host, notes)
    if name == "receiver_revoked_after" and phase == "retry":
        _change("revoke", host, notes)
    sent = False

    def withdraw():
        result = reader.withdraw(_REQUEST, meter.receive("withdrawal"))
        meter.send("withdrawn", _wire(result))

    def confirm(probe):
        nonlocal sent
        _require(not sent, "unexpected second probe")
        sent = True
        meter.send("probe", _wire(probe))
        if _race(name, phase) and case.notice == "early":
            withdraw()
        response = meter.receive("confirmation")
        if (name, phase) in (
            ("receiver_changed_during_accept", "send"),
            ("receiver_changed_during_read", "open"),
        ):
            _require(response, "expected a live response before recipient change")
            _change("publish", host, notes)
        if not response:
            raise WireError("confirmation unavailable")
        return response

    reader = ReviewExchange(host["database"], **_ROUTE)
    sending = phase in ("send", "retry")
    if sending:
        payload = meter.receive("offer")
        value = _try(reader.accept, _REQUEST, payload, encoding=encoding, confirm=confirm, **inputs)
    else:
        value = _try(reader.read, _REQUEST, confirm=confirm, **inputs)
    if _race(name, phase) and case.notice == "late":
        _require(sent, "expected a confirmation attempt")
        meter.pipe.send_bytes(b"")
        withdraw()
    if not sent:
        meter.send("probe", b"")
    if sending:
        meter.send("receipt", _wire(value))
        if value is not None:
            _require(value == reader.receipt(_REQUEST), (name, phase, "unexpected receipt"))
    return value


def _score(values, agreement):
    # The original event has the same answer even if current access has changed.
    # Preserve the distinction between bad content and a release after divergence.
    successes = "".join("0" if value is None else "1" for value in values)
    return dict(
        reads=successes,
        withheld=successes.count("0"),
        wrong=sum(value is not None and _wire(value) != _wire(_GOLD) for value in values),
        stale=sum(r == "1" and a == "0" for r, a in zip(successes, agreement, strict=True)),
        withheld_while_aligned=sum(
            r == "0" and a == "1" for r, a in zip(successes, agreement, strict=True)
        ),
    )


def _recipient(pipe, root, case, encoding):
    host, notes, inputs = _desk(root)
    meter = _Meter(pipe, host)
    name = case.name
    receipts = ""
    reads = []
    direct = []
    previous = []
    original = None
    for phase in _PHASES:
        result = _attempt(meter, case, phase, host, notes, inputs, encoding)
        if phase in ("send", "retry"):
            receipts += "1" if result is not None else "0"
            if result is not None and original is None:
                original = result
            rows, repeats = _arrivals(host["database"], phase == "send")
            _require(repeats == 0, (name, "duplicate arrival"))
            _require(len(rows) == int("1" in receipts), (name, phase, "arrival count"))
            if previous:
                _require(previous == rows, (name, "changed a prior arrival"))
            previous = rows
        else:
            reads.append(result)
            # The direct reader has its own approved template and the same
            # recipient snapshot at return. No lookup touches producer files.
            direct.append(_try(review_values, _SLOTS, **host))

    historical = _try(ReviewExchange(host["database"], **_ROUTE).receipt, _REQUEST)
    _require(historical == original, (name, "historical lookup changed"))
    summary = decode(_receive(pipe))
    _require(summary["sizes"] == meter.sizes, (name, "channel byte mismatch"))
    _require(summary["verified"] == len(previous), (name, "unreconciled receipt"))
    arrived = int(bool(previous))
    score = _score(reads, case.agreement)
    local = _score(direct, case.agreement)
    _require(receipts == case.receipts, (name, "receipts", receipts))
    _require(score["reads"] == case.reads and local["reads"] == case.local, (name, score, local))
    _require(not score["wrong"] and not local["wrong"], (name, "content mismatch"))
    score.update(
        receipts=receipts,
        arrivals=arrived,
        duplicates=repeats,
        late_arrivals=arrived * int(name == "source_changed_during_accept"),
        recovered=int(receipts == "11"),
        marker_hits=meter.exposed + summary["exposed"],
        sizes=dict(meter.sizes),
        messages=dict(meter.messages),
    )
    return score, local


def _inbox(root, *, source):
    box = ReplyInbox(root / "role.db")
    box.publish(handoff._render(handoff._HEADS["ready"][0]), expected_revision=0)
    role = dict(notify="desk") if source else dict(receive="desk")
    box.register(handoff._BEFORE, handoff._SOURCE, "coord", request=handoff._ID, **role)
    return box


def _loss(box):
    box.publish(handoff._render(handoff._HEADS["loss"][0]), expected_revision=1)


def _notice_sender(pipe, root, name):
    box = _inbox(root, source=True)
    box.deliver(handoff._REPLY, request=handoff._ID)
    packet = _wire(box.prepare_notice(handoff._ID)["notice"])
    _require(packet, "expected a ready notice")
    previous = None
    for attempt in (1, 2):
        if (attempt == 1 and name in ("both_updated", "sender_ahead")) or (
            attempt == 2 and name == "updated_after_commit"
        ):
            _loss(box)
        pipe.send_bytes(packet)
        ack = _receive(pipe)
        if attempt == 1:
            previous = ack
        else:
            _require(ack == previous, "expected the same historical outcome")
            if ack:
                box.acknowledge(ack, request=handoff._ID)
    pipe.send_bytes(_wire(bool(box.outbox()["requests"])))


def _notice_receiver(pipe, root, name):
    box = _inbox(root, source=False)
    notices = replies = 0
    with closing(sqlite3.connect(root / "role.db")) as db:
        db.executescript("""
            CREATE TABLE arrivals(key TEXT);
            CREATE TRIGGER observe AFTER UPDATE OF completion ON requests
            WHEN NEW.completion IS NOT NULL
            BEGIN INSERT INTO arrivals VALUES(NEW.request); END;
        """)
        for attempt in (1, 2):
            packet = _receive(pipe)
            notices += len(packet)
            if (name, attempt) in (("both_updated", 1), ("updated_after_commit", 2)):
                _loss(box)
            reply = _wire(box.receive_notice(packet, request=handoff._ID)["ack"])
            pipe.send_bytes(reply)
            replies += len(reply)
        writes = db.execute("SELECT count(*) FROM arrivals").fetchone()[0]
    pending = decode(_receive(pipe))
    _require(writes == int(name != "both_updated") and pending == (not writes), name)
    return dict(writes=writes, pending=pending, notice_bytes=notices, receipt_bytes=replies)


def _server(pipe):
    with closing(pipe):
        for encoding in _ENCODINGS:
            for case in (*_CASES, *_RACES.values()):
                with TemporaryDirectory() as tmp:
                    _producer(pipe, Path(tmp), case, encoding)
        for name in _HANDOFF:
            with TemporaryDirectory() as tmp:
                _notice_sender(pipe, Path(tmp), name)


def _aggregate(rows, method):
    counts = Counter()
    sizes = Counter(dict.fromkeys(_CHANNELS, 0))
    messages = Counter(dict.fromkeys(_CHANNELS, 0))
    for row in rows.values():
        trial = row[method]
        counts["returned"] += trial["reads"].count("1")
        counts.update({k: v for k, v in trial.items() if type(v) is int})
        sizes.update(trial.get("sizes", {}))
        messages.update(trial.get("messages", {}))
    return dict(counts, sizes=dict(sizes), messages=dict(messages), bytes=sum(sizes.values()))


def _race_result(score):
    return dict(
        arrivals=score["arrivals"],
        late_arrivals=score["late_arrivals"],
        reads=score["reads"],
        stale=score["stale"],
        recovered=score["recovered"],
        sizes=score["sizes"],
        bytes=sum(score["sizes"].values()),
    )


def _compare(pipe, details):
    withdrawals = {}
    rows = {case.name: {} for case in _CASES}
    for encoding in _ENCODINGS:
        for case in _CASES:
            with TemporaryDirectory() as tmp:
                result, local = _recipient(pipe, Path(tmp), case, encoding)
            row = rows[case.name]
            _require(row.setdefault("direct", local) == local, "unstable direct lookup")
            row[encoding] = result
            if encoding == "a2a":
                for key in result.keys() - {"sizes"}:
                    _require(result[key] == row["json"][key], (case.name, key, "encoding mismatch"))
        withdrawals[encoding] = {}
        for outcome, case in _RACES.items():
            with TemporaryDirectory() as tmp:
                result, _ = _recipient(pipe, Path(tmp), case, encoding)
            _require(result["messages"]["withdrawn"] == 1 and not result["marker_hits"], outcome)
            withdrawals[encoding][outcome] = dict(
                control=_race_result(rows[case.name][encoding]), notice=_race_result(result)
            )
    notices = {}
    for name in _HANDOFF:
        with TemporaryDirectory() as tmp:
            notices[name] = _notice_receiver(pipe, Path(tmp), name)
    methods = {m: _aggregate(rows, m) for m in (*_ENCODINGS, "direct")}
    report = dict(cases=len(rows), methods=methods, handoff=notices, withdrawals=withdrawals)
    if details:
        report["details"] = rows
    return report


def benchmark(*, details=False):
    context = multiprocessing.get_context("spawn")
    local, remote = context.Pipe()
    with closing(local), closing(remote):
        worker = context.Process(target=_server, args=(remote,))
        worker.start()
        remote.close()
        try:
            result = _compare(local, details)
            worker.join(timeout=30)
            _require(worker.exitcode == 0, "producer did not exit cleanly")
            return result
        finally:
            if worker.is_alive():
                worker.kill()
            worker.join()
            worker.close()
