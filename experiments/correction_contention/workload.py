"""Four ordered streams with the same actions and different sharing of conversations."""

import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from random import Random

import premisewire as pw

from ..correction_choices.study import Trial
from ..correction_frames import study as frames
from ..journal.schedules import reject, require

WORKERS = 4
WORKLOADS = ("fresh", "shared", "replay")
METHODS = ("direct", "read_first", "single")


@dataclass(frozen=True)
class Job:
    case: Trial
    message: frames.Message

    def submit(self, queue, method, packet, *, journal=None, latest=None):
        """The host has the action and permission source independently of the supplied packet."""
        case, item = self.case, self.message
        journal = case.before if journal is None else journal
        send = pw.submit_read_first if method == "read_first" else pw.CorrectionQueue.submit
        return send(
            queue,
            packet,
            journal,
            case.request,
            item.choice,
            conversation=item.name,
            stage=item.stage,
            writer=case.writer,
            latest=(lambda: case.grant(journal)) if latest is None else latest,
        )


def schedule(workload, round_number, flows):
    require(workload in WORKLOADS, "unknown workload")
    openings = {}
    streams = []
    for worker in range(WORKERS):
        prefix = "abcd"[worker] if workload == "fresh" else "a"
        order = list(flows)
        Random(790000 + 10 * round_number + worker).shuffle(order)
        jobs = []
        for flow in order:
            name = prefix + flow.messages[0].name[1:]
            if name not in openings:
                items = tuple(
                    Job(flow.case, frames.message(name, m.stage, m.choice, m.raw))
                    for m in flow.messages
                )
                openings[name] = (flow.menu, items)
            jobs.extend(openings[name][1])
        streams.append(jobs)
    expected = len(flows) * (WORKERS if workload == "fresh" else 1)
    require(len(openings) == expected, "unexpected conversation collision")
    return openings, streams


def prepare(path, workload, openings):
    queue = pw.CorrectionQueue.create(path)
    for name, (menu, jobs) in openings.items():
        case = jobs[0].case
        queue.register(name, menu, case.before, case.request, **case.options(jobs[0].message.stage))
        if workload == "replay":
            for job in jobs:
                reply = job.submit(queue, "direct", job.message.envelope)
                expected = "expanded" if job.message.choice == "all" else "recorded"
                require(reply["outcome"] == expected, "failed to preload a decision")
    return pw.CorrectionQueue(path)


def check_receipts(rows, streams, receipts, replay):
    """Match every delivery to the independently scheduled action and final durable row."""
    wins = Counter()
    counts = Counter()
    expected = set()
    for jobs, replies in zip(streams, receipts, strict=True):
        for job, result in zip(jobs, replies, strict=True):
            item = job.message
            name, stage = item.name, item.stage
            expanded = item.choice == "all"
            seq = None if expanded else rows[name]["sequence"]
            if not expanded:
                require(
                    rows[name]
                    == dict(conversation=name, stage=stage, selection=item.choice, sequence=seq),
                    "wrong recorded decision",
                )
            expected.add((name, stage))
            outcome = result["outcome"]
            require(
                outcome in ("duplicate", "expanded" if expanded else "recorded"), "wrong outcome"
            )
            require(
                result == dict(conversation=name, stage=stage, sequence=seq, outcome=outcome)
                and type(result["sequence"]) is type(seq),
                "wrong receipt",
            )
            counts[outcome] += 1
            if outcome != "duplicate":
                wins[name, stage] += 1
    require(wins == ({} if replay else dict.fromkeys(expected, 1)), "missing or extra winner")
    return counts


def entries(queue):
    result = []
    while page := queue.entries(after=len(result), limit=100):
        for row in page:
            require(row["sequence"] == len(result) + 1, "out of order")
            result.append(row)
    return result


def audit(path, method, workload, openings, streams, receipts):
    queue = pw.CorrectionQueue(path)
    original = entries(queue)
    rows = {row["conversation"]: row for row in original}
    require(len(rows) == len(original) and rows.keys() == openings.keys(), "wrong conversations")
    outcomes = check_receipts(rows, streams, receipts, workload == "replay")
    checked = 0
    for name, (_, jobs) in openings.items():
        for job in jobs:
            item, case = job.message, job.case
            data = item.envelope
            # Check the underlying submission path again after reopening, outside timing.
            reject(job.submit, queue, method, data, latest=lambda: None)
            reject(job.submit, queue, method, data, latest=lambda t=case: t.grant(t.before, 2))
            reject(job.submit, queue, method, data, journal=case.after)
            seq = None if item.choice == "all" else rows[name]["sequence"]
            require(
                job.submit(queue, method, data)
                == dict(conversation=name, stage=item.stage, outcome="duplicate", sequence=seq),
                "lost acknowledgement after restart",
            )
            checked += 1
    require(entries(pw.CorrectionQueue(path)) == original, "reopened log changed")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "damaged log")
        require(not db.execute("PRAGMA foreign_key_check").fetchall(), "dangling decision")
    return dict(entries=len(rows), outcomes=dict(outcomes), reopened=checked, stale=3 * checked)
