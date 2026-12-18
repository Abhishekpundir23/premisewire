"""Send the same review from a Python outbox to independent Python and Node desks."""

import os
import shutil
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.protocol import _hash, decode
from premisewire.review_exchange import verify_exchange_receipt
from premisewire.review_outbox import ReviewOutbox

from ..delivery import _GOLD
from .peers import REQUEST, ROUTE, Node, Python, desk, inputs

_ENCODINGS = ("json", "a2a")
_RECEIVERS = {"python": Python, "node": Node}
# Independent release key in order of acceptance, first read and second read.
# 1 = allowed, 0 = withheld, ! = opened after a known correction.
_KEY = {
    "control": "111",
    "before_arrival": "000",
    "during_accept": "000",
    "during_read": "100",
    "late": "1!0",
    "lost_ack": "100",
    "wrong_task": "1!0",
    "replay": "101",
    "producer_update": "100",
    "recipient_update": "100",
    "offline": "101",
    "lost_arrival": "111",
}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _tickets(host):
    return {row["ticket"] for row in decode(host["pending"].read_bytes())}


def _records(database, table):
    with closing(sqlite3.connect(database)) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone():
            return set()
        rows = db.execute(f"SELECT request,route,offer FROM {table}").fetchall()
        _require(len(set(rows)) == len(rows), "duplicate recipient record")
        return set(rows)


def _record(task, offer):
    scope = _hash(
        [
            "premisewire/review-route/1",
            ROUTE["sender"],
            ROUTE["recipient"],
            task,
            "reviewtool",
            "mira",
        ]
    )
    return REQUEST, scope, offer


def _issue(source, encoding):
    box = ReviewOutbox(source["database"], sender=ROUTE["sender"])
    offer = box.issue(
        REQUEST,
        recipient=ROUTE["recipient"],
        task=ROUTE["task"],
        case_id=source["case_id"],
        reviewer=source["reviewer"],
        encoding=encoding,
        **inputs(source),
    )
    return canonical(offer)


def _trial(name, sender_case, recipient_case, receiver, encoding):
    source, source_notes = sender_case
    target, target_notes = recipient_case
    producer = desk(source)
    current = _issue(source, encoding)
    offer = decode(current)
    identifier = offer["id"] if encoding == "json" else offer["artifactId"]
    row = _record(ROUTE["task"], identifier)
    receipt = None
    evidence = [identifier]
    probes = set()
    phases = []
    flags = []
    counts = dict(notices=0, acks=0, rejected=0, retries=0, receipt_recovered=0)
    saved = None
    changed = False

    def queue():
        return ReviewOutbox(source["database"], sender=ROUTE["sender"])

    def correct(event="revoke"):
        nonlocal changed
        _change(event, source, source_notes)
        changed = True

    def deliver(*, lost=False, wrong=False):
        (job,) = queue().pending()
        _require(
            job["request"] == REQUEST
            and job["task"] == ROUTE["task"]
            and job["recipient"] == ROUTE["recipient"]
            and job["case_id"] == source["case_id"]
            and job["reviewer"] == source["reviewer"]
            and job["notice"]["id"] == identifier,
            "misrouted withdrawal",
        )
        counts["notices"] += 1
        if counts["notices"] > 1:
            counts["retries"] += 1
        reply = receiver.call("wrong_task" if wrong else "withdraw", canonical(job["notice"]))
        _require(reply is not None, "missing withdrawal acknowledgement")
        counts["acks"] += 1
        evidence.append([job["notice"], reply])
        if not lost:
            try:
                recorded = queue().acknowledge(
                    job["sequence"], canonical(reply), recipient=ROUTE["recipient"]
                )
            except WireError:
                if not wrong:
                    raise
                counts["rejected"] += 1
            else:
                _require(not wrong and recorded, "unexpected acknowledgement")
        _require(queue().pending() == ([job] if lost or wrong else []), "wrong outbox state")

    def attempt(stage):
        nonlocal saved
        phase = None

        def confirm(probe):
            nonlocal phase, saved
            _require(
                probe
                == dict(format="premisewire/review-probe/1", id=identifier, nonce=probe["nonce"]),
                "unexpected probe fields",
            )
            _require(phase is None and probe["nonce"] not in probes, "repeated probe")
            probes.add(probe["nonce"])
            if stage == "first":
                if name == "replay":
                    _require(saved is not None, "nothing to replay")
                    phase = "replayed"
                    return saved
                if name == "offline":
                    phase = "offline"
                    return None
            try:
                reply = canonical(producer.confirm(REQUEST, canonical(probe), **inputs(source)))
            except WireError:
                if not changed:
                    raise ValueError("unexpected producer refusal") from None
                phase = "producer_refused"
                return None
            phase = "confirmed"
            if stage == "accept":
                saved = reply
                if name == "during_accept":
                    correct()
                    deliver()
                    phase = "withdrawn"
            elif stage == "first":
                if name in ("during_read", "wrong_task", "late"):
                    correct()
                    if name != "late":
                        deliver(wrong=name == "wrong_task")
                    if name == "during_read":
                        phase = "withdrawn"
                elif name == "recipient_update":
                    _change("publish", target, target_notes)
                    phase = "changed"
            return reply

        if stage == "accept":
            result = receiver.call("accept", current, confirm=confirm, encoding=encoding)
        else:
            result = receiver.call("read", confirm=confirm)
        flags.append("1" if phase else "0")
        # The APIs intentionally give only a generic refusal. Label the last
        # observable event and check the persistent state when no probe ran.
        if phase is None:
            if stage != "accept" and receipt is None:
                _require(not _records(target["database"], "review_exchanges"), "unexpected arrival")
                phase = "missing"
            elif name == "recipient_update":
                phase = "changed"
            else:
                _require(
                    row in _records(target["database"], "review_withdrawals"),
                    "skipped probe without a withdrawal",
                )
                phase = "withdrawn"
        phases.append(phase)
        evidence.append(result)
        return result

    if name == "before_arrival":
        correct()
        deliver()
    receipt = attempt("accept")
    if receipt is not None:
        verify_exchange_receipt(current, receipt, encoding=encoding)
    if name == "lost_arrival":
        other = "json" if encoding == "a2a" else "a2a"
        retry = _issue(source, other)
        receiver.restart()
        second = receiver.call("accept", retry, encoding=other)
        _require(receipt is not None and receipt == second, "failed to recover historical receipt")
        counts["receipt_recovered"] = 1
    elif name == "lost_ack":
        correct()
        deliver(lost=True)
        receiver.restart()
        deliver()
        _require(evidence[-1] == evidence[-2], "withdrawal retry changed response")
    elif name == "producer_update":
        correct("publish")
    statuses = []
    for stage in ("first", "second"):
        result = attempt(stage)
        if result is None:
            statuses.append("held")
        else:
            _require(result == _hash(_GOLD), "wrong report fields")
            statuses.append("stale" if changed else "current")
        if stage == "first" and name in ("late", "wrong_task", "producer_update"):
            deliver()

    _require(receiver.call("receipt") == receipt, "changed arrival receipt")
    arrivals = _records(target["database"], "review_exchanges")
    withdrawals = _records(target["database"], "review_withdrawals")
    _require(arrivals == ({row} if receipt else set()), "inconsistent arrival")
    expected = {row} if changed else set()
    if name == "wrong_task":
        expected.add(_record("other", identifier))
    _require(withdrawals == expected, "wrong withdrawal record")
    returned = sum(s != "held" for s in statuses)
    observed = ("1" if receipt else "0") + "".join(
        {"current": "1", "stale": "!", "held": "0"}[s] for s in statuses
    )
    _require(observed == _KEY[name], f"unexpected outcome in {name}: {observed}")
    return dict(
        accept="accepted" if receipt else "held",
        first=statuses[0],
        second=statuses[1],
        receipt=bool(receipt),
        phases=phases,
        contacted="".join(flags),
        probes=len(probes),
        withdrawn=int(row in withdrawals),
        pending=len(queue().pending()),
        returned=returned,
        stale=statuses.count("stale"),
        fields_checked=returned * len(_GOLD),
        offer_bytes=len(current.encode()),
        **counts,
    ), canonical(evidence)


def _run(folder, template, name, encoding, implementation):
    # Clone only the producer's immutable starting fixture so every comparison
    # has the very same offer ID. Each recipient generates independent tickets.
    original, notes = template
    sender = shutil.copytree(original["database"].parent, folder / "source")
    source = {k: sender / v.name if isinstance(v, Path) else v for k, v in original.items()}
    recipient = _write_case(folder / "target", "mira")
    _require(_tickets(source).isdisjoint(_tickets(recipient[0])), "ticket sets overlap")
    with closing(_RECEIVERS[implementation](recipient[0])) as receiver:
        return _trial(name, (source, notes), recipient, receiver, encoding)


def benchmark(*, details=False):
    if os.name != "posix":
        raise RuntimeError("Use POSIX pipes to replay the recipient study")
    if not shutil.which("node"):
        raise RuntimeError("Install Node.js with node:sqlite to replay the recipient study")
    panel = {}
    methods = {encoding: {label: Counter() for label in _RECEIVERS} for encoding in _ENCODINGS}
    with TemporaryDirectory() as tmp:
        template = _write_case(Path(tmp) / "original", "mira")
        for name in _KEY:
            panel[name] = {}
            baseline = None
            for encoding in _ENCODINGS:
                rows = panel[name][encoding] = {}
                for label in _RECEIVERS:
                    folder = Path(tmp) / name / encoding / label
                    row, evidence = _run(folder, template, name, encoding, label)
                    comparable = {k: v for k, v in row.items() if k != "offer_bytes"}, evidence
                    if baseline is None:
                        baseline = comparable
                    _require(
                        baseline == comparable,
                        f"recipient disagreement: {name}, {label}, {encoding}",
                    )
                    rows[label] = row
                    totals = methods[encoding][label]
                    totals.update({k: v for k, v in row.items() if type(v) is int})
                    totals["arrivals"] += int(row["receipt"])
    result = dict(cases=len(panel), fields=_GOLD, methods=methods)
    if details:
        result["details"] = panel
    return result
