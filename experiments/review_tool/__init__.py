"""Compare one-note MCP calls to a verified CLI queue and the underlying job facts."""

import subprocess
import sys
from collections import Counter
from contextlib import contextmanager
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Timer

from premisewire.observer import RunObserver, build_feed
from premisewire.protocol import decode
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore

from ..review_cause import _expected, _jobs, _wire
from ..review_updates import _checkpoint, _note, _samples

_CASE = "review-tool"
_REVIEWER = "mira"
_HISTORY = "PPF-PFFP"
_PROTOCOL = "2025-11-25"
_CLI = [sys.executable, "-m", "premisewire", "observer"]
_UNAVAILABLE = "Review unavailable. Ask the host to refresh the review."


def _schedule(samples):
    """Each prior visit names the last row displayed, independently of the store."""

    def row(key, select, *, previous=None, opening=1, baseline=1, held=False, withdraw=False):
        note = _note(_CASE, samples, key, select, opening, baseline)
        note.update(version=1, grant="none" if held else select)
        prior = note.copy() if previous else None
        if withdraw:
            note.update(version=2, grant="none")
        return note, previous, prior

    return [
        row("build", "status"),
        row("endpoint", "both"),
        row("interrupted", "status", previous=3),
        row("recovery", "both", previous=4),
        row("combined", "both", opening=5, baseline=5),
        row("pending", "receipt", opening=5, baseline=5, previous=6),
        row("unchanged", "receipt", opening=5),
        row("held", "status", held=True),
        row("repeat", "both", held=True, previous=3),
        row("withdrawn", "status", previous=6, withdraw=True),
        row("receipt", "receipt", opening=5, baseline=5),
        row("retest", "status", previous=6),
    ]


def _publish(path, samples):
    feed = build_feed(case_id=_CASE, samples=samples)
    host = dict(case_id=_CASE, expected=feed["digest"])
    RunObserver(path).apply(feed, **host)
    return feed, host


def _prepare(desk, feed, host, notes, reviewer=_REVIEWER):
    rows = desk.prepare(feed, **host, reviewer=reviewer, notes=notes)
    return [dict(reviewer=reviewer, id=row["id"], ticket=row["ticket"]) for row in rows]


def _confirm(desk, pending):
    shown = [dict(id=row["id"], ticket=row["ticket"]) for row in pending]
    saved = desk.confirm(case_id=_CASE, reviewer=_REVIEWER, shown=shown)
    if saved != [dict(id=row["id"], outcome="saved") for row in pending]:
        raise ValueError("unexpected prior acknowledgement")


def _setup(path, samples):
    TrackedTurnStore.create(path)
    desk = ReviewDesk(path)
    schedule = _schedule(samples)
    seen = {}
    for visit in sorted({r for _, r, _ in schedule if r}):
        prior = [old for _, r, old in schedule if r == visit]
        feed, host = _publish(path, samples[:visit])
        _confirm(desk, _prepare(desk, feed, host, prior))
        for old in prior:
            seen[old["id"]] = _checkpoint(old, visit, feed["digest"])

    feed, host = _publish(path, samples)
    notes = [n for n, _, _ in schedule]
    pending = _prepare(desk, feed, host, notes)
    # Keep only the lookup key, attempt number and original jobs for the reference.
    facts = [dict(_jobs(s), fingerprint=s["fingerprint"]) if s else None for s in samples]
    reference = [
        _expected(facts, dict(**host, reviewer=_REVIEWER, note=dict(n, seen=seen.get(n["id"]))))
        for n in notes
    ]
    packets = desk.explain_pending_reviews(feed, **host, pending=pending)
    if _wire(reference) != _wire(packets):
        raise ValueError("sender disagrees with job records")
    other = _prepare(desk, feed, host, notes[:1], reviewer="dev")
    (swap,) = desk.explain_pending_reviews(feed, **host, pending=other)
    if swap == packets[0] or swap | {"context": packets[0]["context"]} != packets[0]:
        raise ValueError("reviewer control must differ only in its context")
    return desk, feed, host, notes, pending, packets, swap


def _check(frame, rid, expected):
    """Check the entire response including its second, text-only representation."""
    if expected is None:
        result = dict(isError=True, content=[dict(type="text", text=_UNAVAILABLE)])
    else:
        text = frame["result"]["content"][0]["text"]
        if _wire(decode(text)) != _wire(expected):
            raise ValueError("unexpected text response")
        result = dict(
            isError=False, content=[dict(type="text", text=text)], structuredContent=expected
        )
    if _wire(frame) != _wire(dict(jsonrpc="2.0", id=rid, result=result)):
        raise ValueError("unexpected response fields or values")


@contextmanager
def _session(args):
    """Keep a single server alive while the host updates the files or publication."""
    cmd = [*_CLI, "mcp", *args, "--reviewer", _REVIEWER]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as server:
        stop = Timer(30, server.kill)
        stop.start()
        try:

            def send(**fields):
                data = _wire(dict(jsonrpc="2.0", **fields)) + b"\n"
                server.stdin.write(data)
                server.stdin.flush()
                return len(data)

            ids = count(1)

            def call(key, expected):
                rid = next(ids)
                params = dict(name="get_review_cause", arguments=dict(id=key))
                sent = send(id=rid, method="tools/call", params=params)
                raw = server.stdout.readline()
                if not raw.endswith(b"\n"):
                    raise ValueError("expected one MCP response line")
                _check(decode(raw), rid, expected)
                return dict(request=sent, response=len(raw))

            send(
                id=0,
                method="initialize",
                params=dict(
                    protocolVersion=_PROTOCOL,
                    capabilities={},
                    clientInfo=dict(name="study", version="1"),
                ),
            )
            if decode(server.stdout.readline())["result"]["protocolVersion"] != _PROTOCOL:
                raise ValueError("unexpected MCP negotiation")
            send(method="notifications/initialized")
            yield call
            server.stdin.close()
            if server.stdout.read() or server.wait():
                raise ValueError("unexpected server exit or extra output")
        finally:
            if server.poll() is None:
                server.kill()
            stop.cancel()


def _run(root):
    path, feed_file = root / "desk.db", root / "feed.json"
    tickets, queue = root / "pending.json", root / "packets.json"
    samples = _samples(9600, _HISTORY + "F")
    desk, feed, host, notes, pending, packets, swap = _setup(path, samples[:-1])
    feed_file.write_bytes(_wire(feed))
    tickets.write_bytes(_wire(pending))
    queue.write_bytes(_wire(packets))
    args = [
        feed_file,
        "--case",
        _CASE,
        "--expected",
        host["expected"],
        "--database",
        path,
        "--pending",
        tickets,
        "--packets",
        queue,
    ]
    cli = subprocess.check_output([*_CLI, "verify-causes", *args], timeout=30)
    if cli != _wire(packets) + b"\n":
        raise ValueError("CLI disagrees with job reference")
    expected = [
        dict(id=n["id"], attention=p["attention"], cause=p["cause"])
        for n, p in zip(notes, decode(cli), strict=True)
    ]
    rows, failures = [], {}
    first = expected[0]
    key = first["id"]
    with _session(args) as call:
        for row, packet in zip(expected, packets, strict=True):
            sizes = call(row["id"], row)
            rows.append(
                dict(result=row, packet=len(_wire(packet)), payload=len(_wire(row)), **sizes)
            )

        failures["unknown"] = call("other", None)
        call(key, first)
        queue.write_bytes(_wire([swap, *packets[1:]]))
        failures["other_reviewer"] = call(key, None)
        queue.write_bytes(_wire(packets))
        call(key, first)
        queue.write_bytes(_wire([*packets[:-1], packets[-1] | {"cause": None}]))
        failures["damaged_neighbor"] = call(key, None)
        queue.write_bytes(_wire(packets))
        call(key, first)
        feed_file.unlink()
        failures["missing_feed"] = call(key, None)
        feed_file.write_bytes(_wire(feed))
        call(key, first)
        _prepare(desk, feed, host, [notes[-1] | dict(version=2, grant="none")])
        failures["withdrawn_neighbor"] = call(key, None)

    # Remove each invalidated tail entry before starting a new, independent session.
    for size, condition in [(-1, "confirmed_neighbor"), (-2, "publication")]:
        tickets.write_bytes(_wire(pending[:size]))
        queue.write_bytes(_wire(packets[:size]))
        with _session(args) as call:
            call(key, first)
            if condition == "confirmed_neighbor":
                _confirm(desk, [pending[size - 1]])
            else:
                _publish(path, samples)
            failures[condition] = call(key, None)
    return rows, failures, len(cli), len(_wire(feed))


def benchmark(*, details=False):
    """Count call traffic separately from initialization and error controls."""
    with TemporaryDirectory() as root:
        rows, failures, cli, feed = _run(Path(root))
    report = dict(
        history=_HISTORY,
        protocol=_PROTOCOL,
        matches=len(rows),
        attention=Counter(row["result"]["attention"] for row in rows),
        events=Counter((row["result"]["cause"] or {"kind": "none"})["kind"] for row in rows),
        feed_bytes=feed,
        cli_bytes=cli,
        payload_bytes=sum(row["payload"] for row in rows),
        request_bytes=sum(row["request"] for row in rows),
        response_bytes=sum(row["response"] for row in rows),
        rejected=failures,
    )
    if details:
        report["details"] = rows
    return report
