"""Deterministic offline delivery faults between three file-backed replicas."""

import argparse
import hashlib
import platform
import sqlite3
import statistics
import time
from collections import Counter
from pathlib import Path
from struct import Struct
from tempfile import TemporaryDirectory

from premisewire import Replica, canonical, digest, parse, receipt, verify

POLICY, _ = parse("""wire 1 release.825
source ci checks.pass telemetry.sample
source review review.clear telemetry.sample
rule ship release.ready <- checks.pass & review.clear
rule failure !release.ready <- !checks.pass
""")
GOAL = "release.ready"
WRITERS = tuple(sorted(POLICY.sources))
STRATEGIES = ("PWB1 delta", "PWB1 full", "Lean append")
PEER = "receiver"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


# Experimental fixed-policy, trusted append log. Each sender has one writer
# and a single peer. Only the sequence high-water mark survives a restart.
_HEADER = Struct(">BHH")
_ROW = Struct(">hH")
_SEQ = Struct(">H")


def _append_prepare(sender, writer):
    atoms = sorted(POLICY.sources[writer])
    with sender._transaction(write=True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS experiment_ack (seq INTEGER)")
        start = db.execute("SELECT coalesce(max(seq),0) FROM experiment_ack").fetchone()[0]
        events = list(sender._load(db).by_id.values())[start:]
    if not events:
        return None
    frame = bytearray(_HEADER.pack(WRITERS.index(writer), start, len(events)))
    for event in events:
        if event.kind == "retract":
            code = 128 + int(event.value.partition(":")[2])
        else:
            code = atoms.index(event.value.removeprefix("!")) + 1
            if event.value.startswith("!"):
                code = -code
        text = event.evidence.encode()
        frame.extend(_ROW.pack(code, len(text)))
        frame.extend(text)
    return bytes(frame)


def _append_receive(receiver, writer, data):
    index, start, count = _HEADER.unpack_from(data)
    require(writer == WRITERS[index], "wrong append stream")
    atoms = sorted(POLICY.sources[writer])
    offset = _HEADER.size
    with receiver._transaction(write=True) as db:
        log = receiver._load(db)
        new = []
        for seq in range(start + 1, start + count + 1):
            code, size = _ROW.unpack_from(data, offset)
            offset += _ROW.size
            text = data[offset : offset + size].decode()
            offset += size
            if code > 128:
                kind, value = "retract", f"{writer}:{code - 128}"
            else:
                kind = "assert"
                value = ("!" if code < 0 else "") + atoms[abs(code) - 1]
            seen = log.by_id.get(f"{writer}:{seq}")
            if seen:
                require((seen.kind, seen.value, seen.evidence) == (kind, value, text), "fork")
            else:
                event = log.issue(writer, kind, value, text)
                require(event.seq == seq, "append gap")
                new.append(event)
        require(offset == len(data), "frame length mismatch")
        receiver._save(db, new)
    return _SEQ.pack(start + count)


def _append_confirm(sender, ack):
    (seq,) = _SEQ.unpack(ack)
    with sender._transaction(write=True) as db:
        old = db.execute("SELECT coalesce(max(seq),0) FROM experiment_ack").fetchone()[0]
        if seq <= old:
            return False
        require(seq <= len(sender._load(db).by_id), "ack beyond end")
        db.execute("DELETE FROM experiment_ack")
        db.execute("INSERT INTO experiment_ack VALUES (?)", (seq,))
        return True


class Trial:
    def __init__(self, folder, strategy):
        self.folder = Path(folder)
        self.strategy = strategy
        self.sizes = Counter()
        self.lost = {}
        self.reopen()

    def reopen(self):
        self.senders = {w: Replica(self.folder / f"{w}.db", POLICY) for w in WRITERS}
        self.receiver = Replica(self.folder / "receiver.db", POLICY)

    def send(self, writer, *, fault="", retry=False):
        sender = self.senders[writer]
        lean = self.strategy == "Lean append"
        if lean:
            frame = _append_prepare(sender, writer)
        else:
            frame = sender.prepare(PEER, full=self.strategy == "PWB1 full" and not retry)
        require(frame, "expected outstanding observations")
        # Keep only a test oracle. The sender must recover retry bytes from disk.
        if retry:
            require(hashlib.sha256(frame).digest() == self.lost.pop(writer), "retry changed")
        if fault in ("drop", "lost_ack"):
            self.lost[writer] = hashlib.sha256(frame).digest()
        for copy in range(2 if fault == "duplicate" else 1):
            self.sizes["frames"] += 1
            self.sizes["forward"] += len(frame)
            if retry or copy:
                self.sizes["extra_forward"] += len(frame)
            if fault == "drop":
                return
            if lean:
                ack = _append_receive(self.receiver, writer, frame)
            else:
                ack = self.receiver.receive_ack(frame, writers=[writer])
                require(ack == hashlib.sha256(frame).digest(), "incorrect message acknowledgment")
            self.sizes["acks"] += 1
            self.sizes["reverse"] += len(ack)
            if fault == "lost_ack":
                return
            advanced = _append_confirm(sender, ack) if lean else sender.confirm(PEER, ack)
            require(advanced == (copy == 0), "unexpected acknowledgment transition")

    def run(self, rounds, batch):
        self.senders["ci"].record("ci", "assert", "checks.pass", "Run 825 passed")
        self.senders["review"].record("review", "assert", "review.clear", "Review 311 approved")
        self.send("ci", fault="duplicate")
        self.send("review")
        initial = receipt(POLICY, self.receiver.snapshot(), GOAL)
        require(initial["status"] == "supported", "unexpected initial result")
        for step in range(rounds):
            for writer in WRITERS:
                for i in range(batch):
                    self.senders[writer].record(
                        writer,
                        "assert",
                        "telemetry.sample",
                        f"Run 825 {writer} sample {step * batch + i}",
                    )
                if step == 0 and writer == "ci":
                    self.send(writer, fault="lost_ack")
                    self.reopen()
                    self.send(writer, retry=True)
                else:
                    self.send(writer)
        self.senders["ci"].record("ci", "retract", "ci:1", "Run used an outdated fixture")
        self.senders["ci"].record("ci", "assert", "!checks.pass", "Corrected run failed")
        self.send("ci", fault="drop")
        self.senders["review"].record("review", "assert", "telemetry.sample", "Sync complete")
        self.send("review")
        self.reopen()
        local = self.receiver.snapshot()
        seen = {event.id for event in local}
        require(f"review:{rounds * batch + 2}" in seen, "independent update missing")
        require(f"ci:{rounds * batch + 2}" not in seen, "correction already visible")
        prior = verify(POLICY, local, GOAL, initial)
        require(prior["current"] and prior["status"] == "supported", "premature invalidation")
        self.send("ci", retry=True)
        self.reopen()
        received = self.receiver.snapshot()
        expected = tuple(e for sender in self.senders.values() for e in sender.snapshot())
        final = digest(POLICY, received)
        require(final == digest(POLICY, expected) and set(received) == set(expected), "divergence")
        after = verify(POLICY, received, GOAL, initial)
        require(not after["current"] and after["status"] == "refuted", "correction lost")
        require(
            after["withdrawn"] == ["ci:1"] and after["added"] == [f"ci:{rounds * batch + 3}"],
            "unexpected change in evidence",
        )
        for writer, sender in self.senders.items():
            pending = (
                _append_prepare(sender, writer)
                if self.strategy == "Lean append"
                else sender.prepare(PEER)
            )
            require(pending is None, "acknowledgment did not survive reopen")
        return {
            "strategy": self.strategy,
            "events": len(received),
            "digest": final,
            "before": prior,
            "after": after,
            **self.sizes,
            "bytes": self.sizes["forward"] + self.sizes["reverse"],
        }


def benchmark(rounds=8, batch=4, repeats=3):
    if min(rounds, batch, repeats) < 1 or rounds * batch * 2 + 5 > 2048:
        raise ValueError("expected positive parameters and at most 2,048 events")
    rows = {}
    timings = {s: [] for s in STRATEGIES}
    for repeat in range(repeats):
        offset = repeat % len(STRATEGIES)
        for strategy in STRATEGIES[offset:] + STRATEGIES[:offset]:
            with TemporaryDirectory() as folder:
                wall = time.perf_counter_ns()
                cpu = time.process_time_ns()
                row = Trial(folder, strategy).run(rounds, batch)
                elapsed_cpu = time.process_time_ns() - cpu
                elapsed_wall = time.perf_counter_ns() - wall
            require(row == rows.setdefault(strategy, row), "non-repeatable outcome")
            timings[strategy].append((elapsed_cpu, elapsed_wall))
    require(len({r["digest"] for r in rows.values()}) == 1, "strategies did not converge")
    for strategy, row in rows.items():
        cpu, wall = zip(*timings[strategy], strict=True)
        row["cpu_ms"] = round(statistics.median(cpu) / 1e6, 2)
        row["wall_ms"] = round(statistics.median(wall) / 1e6, 2)
    return list(rows.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--batch", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    print(
        canonical(
            {
                **vars(args),
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "platform": platform.system(),
                "arch": platform.machine(),
                "rows": benchmark(**vars(args)),
            }
        )
    )


if __name__ == "__main__":
    main()
