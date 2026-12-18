"""One local review arrival across three fresh interpreters, with a lost reply."""

import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from examples.review_tool_demo import _change, _write_case
from premisewire import ReplyInbox, WireError, canonical
from premisewire.protocol import decode
from premisewire.review_checkpoint import save_review_draft
from premisewire.review_delivery import ReviewDelivery
from premisewire.review_refs import review_refs, review_values

from .. import handoff
from ..restart import _cold
from .outbox import Outbox

_ROUTE = dict(case_id="reviewtool", reviewer="mira")
_REQUEST = "release-1"
_SLOTS = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]
# From the job history. Mira saw the failure and missed the recovery. The
# first receipt expired at revision two. Compare typed JSON, including false.
_GOLD = [
    dict(**_SLOTS[0], revision=3, after="supported", now="unverified"),
    dict(**_SLOTS[1], revision=2, after=False, now="unverified"),
]
_METHODS = ("direct", "outbox", "delivery")


@dataclass(frozen=True)
class _Case:
    name: str
    before: str
    between: str
    first: str
    retry: str


# Eligibility is explicit, independent of any receipt. A fixed layout can
# ignore an absent or reordered draft. Every arm still needs its live grants.
_CASES = (
    _Case("restart_before_send", "", "", "skip", "all"),
    _Case("lost_reply", "", "", "all", "all"),
    _Case("revoked_early", "revoke", "", "none", "none"),
    _Case("rerun_early", "publish", "", "none", "none"),
    _Case("missing_draft", "hide", "", "direct", "direct"),
    _Case("draft_restored", "hide", "restore", "direct", "all"),
    _Case("feed_restored", "unavailable", "online", "none", "all"),
    _Case("revoked_late", "", "revoke", "all", "none"),
    _Case("rerun_late", "", "publish", "all", "none"),
    _Case("deleted_late", "", "hide", "all", "direct"),
    _Case("confirmed_late", "", "confirm", "all", "none"),
    _Case("wrong_order", "reverse", "", "direct", "direct"),
)
_HANDOFF = ("lost_reply", "loss_early", "loss_late")


def _require(ok, context):
    if not ok:
        raise ValueError(context)


def _files(root):
    return dict(
        feed=root / "feed.json",
        packets=root / "packets.json",
        pending=root / "pending.json",
        checkpoint=root / "draft",
    )


def _reader(method, root):
    return (ReviewDelivery if method == "delivery" else Outbox)(root / "desk.db", **_ROUTE)


def _enqueue(root):
    for case in _CASES:
        folder = root / case.name
        host, _ = _write_case(folder, _ROUTE["reviewer"])
        menu = review_refs(_SLOTS, **host)
        draft = menu[::-1] if case.before == "reverse" else menu
        digest = save_review_draft(folder / "draft", canonical(draft), menu)
        for method in ("outbox", "delivery"):
            _reader(method, folder).enqueue(
                _REQUEST, slots=_SLOTS, expected=host["expected"], digest=digest
            )
        # An independent witness observes each real recipient commit. No
        # application consults this log to decide whether to attempt a write.
        with closing(sqlite3.connect(host["database"])) as db:
            db.executescript("""
                CREATE TABLE witness(method TEXT);
                CREATE TRIGGER product_write AFTER UPDATE OF state ON review_deliveries
                WHEN NEW.state='accepted'
                BEGIN INSERT INTO witness VALUES ('delivery'); END;
                CREATE TRIGGER app_write AFTER INSERT ON app_recipient
                BEGIN INSERT INTO witness VALUES ('outbox'); END;
            """)
    for name in _HANDOFF:
        handoff._Handoff(root / ("handoff-" + name))


def _intervene(folder, change):
    files = _files(folder)
    if change in ("", "reverse"):
        return
    if change == "hide":
        files["checkpoint"].rename(folder / "offline")
    elif change == "restore":
        (folder / "offline").rename(files["checkpoint"])
    elif change == "online":
        files["feed"].with_suffix(".offline").rename(files["feed"])
    else:
        path = folder / "desk.db"
        with closing(sqlite3.connect(path)) as db:
            (note,) = db.execute(
                "SELECT note FROM review_displays WHERE reviewer='mira' AND note_id='brief'"
            ).fetchone()
        _change(change, dict(database=path, **files, **_ROUTE), [decode(note)])


def _direct(folder):
    files = _files(folder)
    files.pop("checkpoint")
    expected = (folder / "expected.txt").read_text().strip()
    path = folder / "desk.db"
    values = review_values(_SLOTS, database=path, expected=expected, **files, **_ROUTE)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO witness VALUES ('direct')")
    return values


def _attempt(method, folder, retry):
    """Drop the first acknowledgement. Ask for fresh answers separately on retry."""
    start = perf_counter_ns()
    if method == "direct":
        try:
            values = _direct(folder)
        except WireError:
            values = None
    else:
        reader = _reader(method, folder)
        files = _files(folder)
        (work,) = reader.outbox()
        request = work["request"]
        try:
            receipt = reader.deliver(request, **files)
        except WireError:
            receipt = None
        if retry and receipt is not None:
            reader.acknowledge(request, receipt)
        elapsed = (perf_counter_ns() - start) // 1000
        if not retry:
            return None, elapsed
        try:
            values = reader.read(request, **files)
        except WireError:
            values = None
        return values, elapsed
    return values, (perf_counter_ns() - start) // 1000


def _network(root, retry):
    """An analogous two-inbox decision. No checkpoint, draft fields or review desk."""
    rows = {}
    for name in _HANDOFF:
        folder = root / ("handoff-" + name)
        sender = ReplyInbox(folder / "sender.db")
        recipient = ReplyInbox(folder / "recipient.db")
        if name == ("loss_late" if retry else "loss_early"):
            for box in (sender, recipient):
                box.publish(
                    handoff._render(handoff._HEADS["loss"][0]),
                    expected_revision=box.checkpoint()["revision"],
                )
        (work,) = sender.outbox()["requests"]
        request = work["request"]
        ack = recipient.notice_ack(request) if retry else None
        if retry:
            _require((ack is not None) == (name != "loss_early"), (name, "receipt lookup"))
        if ack is None:
            packet = sender.prepare_notice(request)["notice"]
            if packet is not None:
                ack = recipient.receive_notice(packet, request=request)["ack"]
        if not retry:
            _require((ack is not None) == (name != "loss_early"), name)
            continue
        if ack is not None:
            sender.acknowledge(ack, request=request)
        with closing(sqlite3.connect(folder / "recipient.db")) as db:
            writes = db.execute("SELECT count(*) FROM effects").fetchone()[0]
        pending = bool(sender.outbox()["requests"])
        _require(writes == int(name != "loss_early") and pending == (not writes), name)
        rows[name] = dict(writes=writes, pending=pending)
    return rows


def _witness(folder):
    with closing(sqlite3.connect(folder / "desk.db")) as db:
        return Counter(r[0] for r in db.execute("SELECT method FROM witness"))


def _batch(root, retry, rotation):
    rows = {}
    durations = {m: [] for m in _METHODS}
    for index, case in enumerate(_CASES):
        folder = root / case.name
        _intervene(folder, case.between if retry else case.before)
        if not retry and case.first == "skip":
            continue
        if retry:
            before = _witness(folder)
        offset = (rotation + index) % len(_METHODS)
        calls = {}
        for method in _METHODS[offset:] + _METHODS[:offset]:
            values, us = _attempt(method, folder, retry)
            if not retry:
                if method == "direct":
                    _require((values is not None) == (case.first in ("all", method)), case.name)
                if values is not None:
                    _require(canonical(values) == canonical(_GOLD), "wrong direct answer")
                continue
            calls[method] = values
            if case.first == "all":
                durations[method].append(us)
        if retry:
            rows[case.name] = _score(case, folder, before, _witness(folder), calls)
    network = _network(root, retry)
    if retry:
        return rows, network, durations


def _score(case, folder, before, after, answers):
    with closing(sqlite3.connect(folder / "desk.db")) as db:
        (confirmed,) = db.execute("SELECT acknowledged FROM app_queue").fetchone()
    state = _reader("delivery", folder).status(_REQUEST)["state"]
    rows = {}
    for method in _METHODS:
        first = case.first in ("all", method)
        current = case.retry in ("all", method)
        due = first or current
        prior, new = before[method], after[method] - before[method]
        answer = answers[method]
        row = dict(
            due=int(due),
            writes=after[method],
            duplicates=max(0, after[method] - 1),
            stale_writes=prior * int(not first) + new * int(not current),
            lost_valid=int(due and not after[method]),
            wrong_reads=int(
                answer is not None and (not current or canonical(answer) != canonical(_GOLD))
            ),
            valid_withheld=int(answer is None and current),
            readable=int(answer is not None),
        )
        _require(prior == int(first), (case.name, method, "first commit"))
        if method != "direct":
            closed = state == "acknowledged" if method == "delivery" else bool(confirmed)
            _require(closed == due, (case.name, method, "acknowledgement"))
            queued = _reader(method, folder).outbox()
            _require([r["request"] for r in queued] == ([] if due else [_REQUEST]), case.name)
            if method == "delivery":
                _require(state == ("acknowledged" if due else "pending"), case.name)
            row["recovered_ack"] = int(prior and closed)
        rows[method] = row
    return rows


def _retention(root):
    """Inspect only added logical records. The desk and fixture already contain answers."""
    queries = dict(
        direct=(),
        outbox=("SELECT * FROM app_queue", "SELECT * FROM app_recipient"),
        delivery=("SELECT * FROM review_deliveries",),
    )
    stored = {
        m: dict(rows=0, route_rows=0, answer_rows=0, ticket_rows=0, ref_rows=0) for m in _METHODS
    }
    for case in _CASES:
        folder = root / case.name
        tickets = [r["ticket"] for r in decode((folder / "pending.json").read_bytes())]
        with closing(sqlite3.connect(folder / "desk.db")) as db:
            for method, queries_for_method in queries.items():
                counts = stored[method]
                for query in queries_for_method:
                    for row in db.execute(query):
                        text = "\n".join(map(str, row))
                        counts["rows"] += 1
                        counts["route_rows"] += int(_ROUTE["reviewer"] in row)
                        counts["ticket_rows"] += int(any(t in text for t in tickets))
                        counts["ref_rows"] += int("r1." in text)
                        counts["answer_rows"] += int(
                            any(t in text for t in ("supported", "unverified", "false", '"after"'))
                        )
    return stored


def _summarize(root, rows, network):
    for case, scores in rows.items():
        _require(scores["delivery"] == scores["outbox"], (case, "outbox mismatch"))
    methods = {}
    for method in _METHODS:
        totals = Counter()
        for scores in rows.values():
            totals.update(scores[method])
        for field in ("lost_valid", "stale_writes", "wrong_reads", "valid_withheld"):
            _require(totals[field] == 0, (method, field))
        if method != "direct":
            _require(totals["duplicates"] == 0, method)
        methods[method] = dict(totals)
    return dict(
        cases=len(rows), methods=methods, stored=_retention(root), handoff=network, details=rows
    )


def benchmark(*, details=False, repeats=0):
    """Repeat whole experiments for timings. Omit the clock by default."""
    if type(repeats) is not int or not 0 <= repeats <= 100:
        raise ValueError("expected 0 to 100 repeats")
    previous = None
    batches = []
    durations = {m: [] for m in _METHODS}
    for i in range(repeats or 1):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _cold(_enqueue, root)
            _cold(_batch, root, False, i)
            (rows, network, elapsed), wall = _cold(_batch, root, True, i)
            result = _summarize(root, rows, network)
            _require(previous is None or previous == result, "inconsistent repeats")
            previous = result
            batches.append(wall)
            for method in _METHODS:
                durations[method].extend(elapsed[method])
    if not details:
        result.pop("details")
    if repeats:
        result["timing"] = dict(
            repeats=repeats,
            calls_per_method=len(durations["delivery"]),
            retry_batch_median_us=int(median(batches)),
            lost_reply_median_us={m: int(median(samples)) for m, samples in durations.items()},
        )
    return result
