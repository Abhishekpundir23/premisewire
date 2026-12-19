"""Send the same observations to two SQLite replicas in different groups."""

import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import Replica, canonical, digest, receipt, verify_visibility

from ..changes.oracle import _classify
from ..changes.scenarios import cases


def _require(ok):
    if not ok:
        raise ValueError("inconsistent replica replay")


def _delivery(sender, peer, receiver, writers):
    frame = sender.prepare(peer)
    _require(frame is not None)
    first = receiver.receive_ack(frame, writers=writers)
    # Discard the first reply and reopen both databases before redelivery.
    recovered = Replica(sender.path, sender.policy)
    receiver = Replica(receiver.path, receiver.policy)
    original = receiver.observations()
    retry = recovered.retry(peer)
    _require(retry == frame)
    ack = receiver.receive_ack(retry, writers=writers)
    _require(ack == first and receiver.observations() == original)
    _require(recovered.confirm(peer, ack) and recovered.prepare(peer) is None)
    return len(frame)


def _check(receiver, goal, expected, cuts, counts):
    report = receiver.visibility(goal)
    before, after, groups = receiver.observations()
    _require(report == verify_visibility(before, after, goal, report, boundaries=groups))
    _require(len(report["steps"]) == len(expected) - 1 == len(groups))
    _require(
        report["complete"]
        and report["findings"]
        == {k: "yes" if value else "no" for k, value in _classify(expected).items()}
    )
    for n, (step, d) in enumerate(zip(report["steps"], cuts, strict=True), 1):
        change = "none" if expected[n] == expected[n - 1] else "evidence"
        if expected[n]["status"] != expected[n - 1]["status"]:
            change = "verdict"
        _require(step["snapshot"] == d and step["status"] == expected[n]["status"])
        _require(step["change"] == change and step["kind"] == "commit")
    # A saved reader can resume from the preceding observed decision.
    if len(cuts) > 1:
        last = receiver.visibility(goal, since=cuts[-2])
        _require(last["steps"] == report["steps"][-1:])
        counts["resumed"] += 1
    with closing(sqlite3.connect(receiver.path)) as db:
        rows, size = db.execute("SELECT count(*),sum(length(checksum)) FROM pw_commits").fetchone()
        _require(rows == len(groups) and size == 32 * rows)
    counts.update(
        commits=rows,
        checksum_bytes=size,
        boundary_json_bytes=len(canonical(groups).encode()),
        report_bytes=len(canonical(report).encode()),
    )
    return report


def replay(histories=None):
    metrics = {peer: Counter() for peer in ("single", "paired")}
    cases_seen = 0
    differences = Counter()
    with TemporaryDirectory() as root:
        for key, policy, events, goal, final in cases() if histories is None else histories:
            cases_seen += 1
            sender = Replica(Path(root) / f"{key}-origin.db", policy)
            receivers = {peer: Replica(Path(root) / f"{key}-{peer}.db", policy) for peer in metrics}
            expected = {peer: [receipt(policy, (), goal)] for peer in metrics}
            cuts = {peer: [] for peer in metrics}
            for i, event in enumerate(events, 1):
                saved = sender.record(event.agent, event.kind, event.value, event.evidence)
                _require(saved == event)
                for peer, receiver in receivers.items():
                    if peer == "paired" and i % 2 and i < len(events):
                        continue
                    nbytes = _delivery(sender, peer, receiver, list(policy.sources))
                    metrics[peer].update(retries=1, initial_frame_bytes=nbytes)
                    # Direct application log at the known delivery cuts.
                    expected[peer].append(receipt(policy, events[:i], goal))
                    cuts[peer].append(digest(policy, events[:i]))
            reports = [
                _check(db, goal, expected[peer], cuts[peer], metrics[peer])
                for peer, db in receivers.items()
            ]
            a, b = reports
            _require(
                a["after"] == b["after"] == final and a["after_snapshot"] == b["after_snapshot"]
            )
            different = [k for k in a["findings"] if a["findings"][k] != b["findings"][k]]
            differences.update(different)
            differences["any"] += bool(different)
    return dict(cases=cases_seen, receivers=metrics, differences=differences)


if __name__ == "__main__":
    print(canonical(replay()))
