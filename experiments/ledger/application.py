"""Compare two SQLite queues on the same successful review and acknowledgment workload.

The application owns trusted ordered jobs, immutable rules and a single reviewer session.
It neither consumes external receipts nor checks for withdrawals or duplicate deliveries.
"""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns

from premisewire import canonical

from ..policy_exchange.scenarios import lookup
from . import _bytes, _check, _ledger, _plan, _score
from .scenarios import NOTES, VERSIONS, answers, histories

METHODS = ("application", "ledger")


def _update(state, current, epoch):
    """Keep the displayed summaries themselves, without retaining earlier job histories."""
    previous = state["answers"]
    pending = {row["id"]: row for row in state["pending"]}
    for note in NOTES:
        name = note["id"]
        changed = [goal for goal in note["goals"] if current[goal] != previous[goal]]
        if not changed:
            continue
        if name not in pending:
            pending[name] = dict(id=name, first_epoch=epoch, updates=0, changes=[])
        row = pending[name]
        row["updates"] += 1
        row["last_epoch"] = epoch
        changes = {item["goal"]: item for item in row["changes"]}
        for goal in changed:
            if goal not in changes:
                changes[goal] = dict(goal=goal, baseline=previous[goal], observed=[])
            item = changes[goal]
            item["current"] = current[goal]
            if current[goal] not in item["observed"]:
                item["observed"].append(current[goal])
        row["changes"] = [changes[g] for g in note["goals"] if g in changes]
    state.update(
        epoch=epoch,
        answers=current,
        pending=[pending[n["id"]] for n in NOTES if n["id"] in pending],
    )


def _apply(path, step, ack=None):
    approval = step.host["approval"]
    epoch = approval["epoch"]
    key = approval["reviewer"], step.feed["case"]
    enroll = epoch == 1 and ack is None
    if ack is None:
        current = answers(lookup(step.feed, approval["opening"]), step.version)
    mode = "rwc" if enroll else "rw"
    with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True)) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        if enroll:
            db.execute("""CREATE TABLE summaries (
                reviewer TEXT NOT NULL, case_id TEXT NOT NULL, body TEXT NOT NULL,
                PRIMARY KEY (reviewer, case_id)) WITHOUT ROWID""")
            state = dict(epoch=epoch, answers=current, pending=[])
        else:
            (raw,) = db.execute(
                "SELECT body FROM summaries WHERE reviewer=? AND case_id=?", key
            ).fetchone()
            state = json.loads(raw)
            if ack is None:
                if epoch != state["epoch"] + 1:
                    raise ValueError("application expected the next ordered update")
                _update(state, current, epoch)
            else:
                if epoch != state["epoch"] or not any(n["id"] == ack for n in state["pending"]):
                    raise ValueError("application acknowledgment is not pending at this epoch")
                state["pending"] = [n for n in state["pending"] if n["id"] != ack]
        db.execute(
            """INSERT INTO summaries VALUES(?,?,?)
            ON CONFLICT(reviewer,case_id) DO UPDATE SET body=excluded.body""",
            (*key, json.dumps(state, separators=(",", ":"))),
        )
        db.commit()
    return state["pending"]


def _application(path, history, acknowledge):
    reports = []
    for epoch, step in enumerate(history.steps, 1):
        pending = _apply(path, step)
        reports.append(pending)
        if acknowledge and epoch == 3:
            kept = _apply(path, step, "citation")
            if kept != [n for n in pending if n["id"] != "citation"]:
                raise ValueError("application removed the wrong note")
    return reports


def _size(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        (row,) = db.execute("SELECT reviewer,case_id,body FROM summaries")
    return sum(len(value.encode()) for value in row)


def _sweep(plans, rotation):
    files, cpu, wall = Counter(), Counter(), Counter()
    methods = {
        m: dict(pending=0, missed=0, distinct_missed=0, unnecessary=0, retained_bytes=0)
        for m in METHODS
    }
    with TemporaryDirectory() as directory:
        for i, (history, truth, ack) in enumerate(plans):
            required = [[n["id"] for n in rows] for rows in truth]
            order = METHODS if (i + rotation) % 2 == 0 else reversed(METHODS)
            for method in order:
                path = Path(directory).absolute() / f"{method}-{i}.sqlite"
                if rotation:
                    start, tick = perf_counter_ns(), process_time_ns()
                if method == "application":
                    reports = _application(path, history, ack)
                else:
                    reports, _ = _ledger(path, history, ack, probe=False)
                if rotation:
                    cpu[method] += process_time_ns() - tick
                    wall[method] += perf_counter_ns() - start
                if method == "application":
                    if reports != truth:
                        raise ValueError("application summaries differ from raw job transitions")
                    queue = [[n["id"] for n in rows] for rows in reports]
                    retained = _size(path)
                else:
                    queue = _check(reports, truth)
                    retained = _bytes(path)
                _score(queue, required, methods[method])
                methods[method]["retained_bytes"] += retained
                files[method] += path.stat().st_size
    return methods, dict(files), dict(cpu_ns=cpu, wall_ns=wall)


def study(*, measure=False):
    plans = [(h, *_plan(h)) for h in histories()]
    keys = {h.key for h, _, _ in plans}
    feeds = {h.steps[-1].feed["digest"] for h, _, _ in plans}
    if (len(plans), len(keys), len(feeds)) != (72, 72, 72):
        raise ValueError("expected 72 distinct paired histories")
    methods, files, _ = _sweep(plans, 0)
    report = dict(
        histories=len(plans),
        notes=len(plans) * len(NOTES) * (len(VERSIONS) - 1),
        required=sum(len(rows) for _, truth, _ in plans for rows in truth),
        acknowledged=sum(ack for _, _, ack in plans),
        methods=methods,
    )
    if measure:
        samples = [_sweep(plans, rotation) for rotation in range(1, 4)]
        if any(counts != methods for counts, _, _ in samples):
            raise ValueError("timed sweep changed review decisions or retained state")
        report["sqlite_bytes"] = files
        report["timing"] = dict(repeats=len(samples))
        for clock in ("cpu_ns", "wall_ns"):
            report["timing"][clock] = {
                m: median(times[clock][m] for _, _, times in samples) for m in METHODS
            }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true", help="time three additional sweeps")
    print(canonical(study(**vars(parser.parse_args()))))
