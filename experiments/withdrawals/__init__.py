"""Recover sender withdrawals after a hard exit. All agents run on one machine."""

import multiprocessing
import os
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _PIN, _change, _write_case
from premisewire import WireError, canonical
from premisewire.protocol import _hash, decode
from premisewire.review_exchange import ReviewExchange, verify_exchange_receipt
from premisewire.review_outbox import ReviewOutbox

from ..delivery import _GOLD, _SLOTS
from .application import Application

_FIELD = {"qa": 0, "pack": 1, "release": 1}
_PEERS = tuple(_FIELD)
_METHODS = ("probe", "app", "outbox")
_REQUEST = "report"
_EXIT = 73


@dataclass(frozen=True)
class _Case:
    name: str
    event: str
    affected: str
    timing: str = "before"


# Independent policy key, in _PEERS order. The first two offers bind the full
# queue, even though Pack only asks for Audit. Release binds just Audit.
_CASES = (
    _Case("unchanged", "", "000"),
    _Case("restart", "revoke", "110"),
    _Case("lost_ack", "revoke", "110", "during"),
    _Case("reordered", "revoke", "110", "during"),
    _Case("misrouted", "revoke", "110", "during"),
    _Case("lost_notice", "revoke", "110", "during"),
    _Case("partition", "revoke", "110", "during"),
    _Case("in_flight", "revoke", "110", "during"),
    _Case("late", "revoke", "110", "after"),
    _Case("unseen", "", "110"),
    _Case("confirmed", "confirm", "111"),
    _Case("published", "publish", "111"),
)


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _route(peer):
    return dict(case_id="reviewtool", reviewer="mira", recipient=peer, task=f"{peer}-7")


def _desk(root, peer):
    return ReviewExchange(root / "desk.db", sender="build", **_route(peer))


def _queue(method, root):
    cls = {"app": Application, "outbox": ReviewOutbox}[method]
    return cls(root / "desk.db", sender="build")


def _inputs(root, peer):
    prefix = "single-" if peer == "release" else ""
    return dict(
        slots=[_SLOTS[_FIELD[peer]]],
        expected=_PIN,
        feed=root / "feed.json",
        pending=root / f"{prefix}pending.json",
        packets=root / f"{prefix}packets.json",
    )


def _setup(root):
    host, notes = _write_case(root, "mira")
    for key in ("pending", "packets"):
        rows = decode(host[key].read_bytes())
        (root / f"single-{key}.json").write_bytes(canonical([rows[1]]).encode())
    return host, notes


def _issuer(pipe, root, method, event):
    host, notes = _setup(root)
    offers = {}
    for peer in _PEERS:
        inputs = _inputs(root, peer)
        if method == "probe":
            offer = _desk(root, peer).offer(_REQUEST, **inputs)
        else:
            offer = _queue(method, root).issue(_REQUEST, **_route(peer), **inputs)
        offers[peer] = offer
    pipe.send_bytes(canonical(offers).encode())
    _require(pipe.poll(60) and pipe.recv_bytes() == b"commit", "missing commit signal")
    if event:
        _change(event, host, notes)
    # No opportunity to notify recipients or pass an in-memory job list back.
    os._exit(_EXIT)


@contextmanager
def _start(root, method, event):
    context = multiprocessing.get_context("spawn")
    local, remote = context.Pipe()
    with closing(local), closing(remote):
        worker = context.Process(target=_issuer, args=(remote, root, method, event))
        worker.start()
        remote.close()
        try:
            _require(local.poll(60), "no producer offers")
            offers = decode(local.recv_bytes())

            def interrupt():
                local.send_bytes(b"commit")
                worker.join(timeout=60)
                _require(worker.exitcode == _EXIT, "issuer missed the restart boundary")

            yield offers, interrupt
            _require(worker.exitcode == _EXIT, "issuer was never interrupted")
        finally:
            if worker.is_alive():
                worker.kill()
            worker.join()
            worker.close()


def _dispatch(method, source, root, name, counts):
    """Recover from only the producer database and trusted local routing."""
    sent, accepted = [], []
    if method == "probe":
        return sent, accepted
    for attempt in range(2):
        queue = _queue(method, source)
        jobs = queue.pending()
        replies = []
        for job in jobs:
            peer = job["recipient"]
            _require(
                peer in _PEERS
                and job["sender"] == "build"
                and job["request"] == _REQUEST
                and all(job[k] == v for k, v in _route(peer).items()),
                "wrong dispatch route",
            )
            notice = canonical(job["notice"]).encode()
            counts["notices"] += 1
            counts["retries"] += attempt
            counts["control_bytes"] += len(notice)
            sent.append(peer)
            if peer == "qa" and (name == "partition" or (name == "lost_notice" and not attempt)):
                continue
            receipt = _desk(root / peer, peer).withdraw(job["request"], notice)
            raw = canonical(receipt).encode()
            counts["acks"] += 1
            counts["control_bytes"] += len(raw)
            if peer == "qa" and name == "lost_ack" and not attempt:
                continue
            replies.append((job["sequence"], peer, raw))
        if name == "reordered":
            replies.reverse()
        for sequence, peer, raw in replies:
            if name == "misrouted" and peer == "qa" and not attempt:
                # The host has associated an authentic QA reply with Pack's job.
                other = next(j for j in jobs if j["recipient"] == "pack")
                try:
                    queue.acknowledge(other["sequence"], raw, recipient=peer)
                except WireError:
                    counts["rejected"] += 1
                    continue
                raise ValueError("crossed acknowledgement was accepted")
            _require(queue.acknowledge(sequence, raw, recipient=peer), "unexpected duplicate ack")
            accepted.append(peer)
    counts["unresolved"] = len(_queue(method, source).pending())
    return sent, accepted


def _withdrawn(database, peer, offer):
    # Inspect actual receiver writes rather than inferring delivery from a
    # refused read (the confirmation service could also have refused it).
    with closing(sqlite3.connect(database)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='review_withdrawals'").fetchone():
            return "0"
        scope = _hash(
            ["premisewire/review-route/1", "build", peer, f"{peer}-7", "reviewtool", "mira"]
        )
        rows = db.execute("SELECT request,route,offer FROM review_withdrawals").fetchall()
        _require(not rows or rows == [(_REQUEST, scope, offer["id"])], "unexpected receiver record")
        return "1" if rows else "0"


_COUNTS = (
    "probes",
    "confirmations",
    "read_bytes",
    "notices",
    "acks",
    "control_bytes",
    "rejected",
    "retries",
    "unresolved",
)


def _trial(root, method, case):
    root.mkdir(parents=True)
    source = root / "producer"
    counts = Counter(dict.fromkeys(_COUNTS, 0))
    receipts = {}
    sent, accepted = [], []

    def deliver():
        nonlocal sent, accepted
        # Surface queue failures separately from correctly refused reports.
        try:
            sent, accepted = _dispatch(method, source, root, case.name, counts)
        except (WireError, OSError, EOFError) as exc:
            raise ValueError("withdrawal dispatch failed") from exc

    def confirm(peer, probe, *, opening=False, race=False):
        raw = canonical(probe).encode()
        if opening:
            counts["probes"] += 1
            counts["read_bytes"] += len(raw)
        reply = _desk(source, peer).confirm(_REQUEST, raw, **_inputs(source, peer))
        response = canonical(reply).encode()
        if opening:
            counts["confirmations"] += 1
            counts["read_bytes"] += len(response)
        if race:
            interrupt()
            if case.timing == "during":
                deliver()
        return response

    with _start(source, method, case.event) as (offers, interrupt):
        for peer in _PEERS:
            folder = root / peer
            _setup(folder)
            receipt = _desk(folder, peer).accept(
                _REQUEST,
                canonical(offers[peer]).encode(),
                confirm=lambda probe, p=peer: confirm(p, probe),
                **_inputs(folder, peer),
            )
            verify_exchange_receipt(offers[peer], receipt)
            receipts[peer] = receipt

        if case.timing == "before":
            interrupt()
            deliver()

        reads = []
        for turn in range(2):
            opened = ""
            for peer in _PEERS:
                folder = root / peer
                race = not turn and peer == "qa" and case.timing != "before"
                try:
                    result = _desk(folder, peer).read(
                        _REQUEST,
                        confirm=lambda probe, p=peer, r=race: confirm(
                            p, probe, opening=True, race=r
                        ),
                        **_inputs(folder, peer),
                    )
                except WireError:
                    opened += "0"
                else:
                    gold = [_GOLD[_FIELD[peer]]]
                    _require(canonical(result) == canonical(gold), "wrong report contents")
                    opened += "1"
                if race and case.timing == "after":
                    deliver()
            reads.append(opened)

    withdrawn = ""
    for peer in _PEERS:
        folder = root / peer
        _require(_desk(folder, peer).receipt(_REQUEST) == receipts[peer], "changed arrival")
        withdrawn += _withdrawn(folder / "desk.db", peer, offers[peer])
    known = case.name != "unseen"
    risk = case.affected if known else "000"

    def count(mask, outcome, pair):
        return sum(m + value == pair for m, value in zip(mask, outcome, strict=True))

    stale = sum(count(case.affected, row, "11") for row in reads)
    return dict(
        affected=case.affected,
        known=known,
        first=reads[0],
        second=reads[1],
        withdrawn=withdrawn,
        sent=sent,
        accepted=accepted,
        known_affected=risk.count("1"),
        unseen_affected=0 if known else case.affected.count("1"),
        stale=stale if known else 0,
        unseen_stale=0 if known else stale,
        missed=count(risk, withdrawn, "10"),
        unnecessary=count(risk, withdrawn, "01"),
        returned=sum(row.count("1") for row in reads),
        withheld_current=sum(count(case.affected, row, "00") for row in reads),
        messages=counts["notices"] + counts["acks"],
        **counts,
    )


def benchmark(*, details=False):
    panel = {}
    methods = {}
    with TemporaryDirectory() as folder:
        for method in _METHODS:
            totals = Counter()
            for case in _CASES:
                row = _trial(Path(folder) / method / case.name, method, case)
                panel.setdefault(case.name, {})[method] = row
                totals.update({k: v for k, v in row.items() if type(v) is int})
            methods[method] = dict(totals)
    result = dict(cases=len(panel), peers=list(_PEERS), methods=methods)
    if details:
        result["details"] = panel
    return result
