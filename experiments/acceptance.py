"""Offline acceptance versus detached reads. Run python -m experiments.acceptance."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from premisewire import AcceptanceLog, ReplyInbox, canonical, issue_reply

from .checkpoint import _ABSENT, _BEFORE, _DOCS, _FAIL, _NOTE, _RENEW, _REVIEW, _render

_DETACHED = ("one_read", "two_reads", "revision_cas")
_METHODS = (*_DETACHED, "atomic_sql", "premisewire")
_ID = "review-1"
_ROUTE = {"authority": "builds", "destination": "desk"}


@dataclass(frozen=True)
class _Case:
    # Handwritten expectation at the first decision point, independent of
    # which view a detached read happens to retain.
    truth: str = "eligible"
    changes: tuple = ()
    fault: str = ""
    correct_before_archive: bool = False


_PHASES = ("before", "between", "after")
_EVENTS = {
    "loss": (_FAIL, "lost"),
    "replacement": (_RENEW, "renewed"),
    "unrelated": (_DOCS, "eligible"),
    "note": (_NOTE, "eligible"),
    "outage": (_ABSENT, "blocked"),
}
_CASES = {
    f"{name}_{phase}": _Case(label, ((phase, view),))
    for name, (view, label) in _EVENTS.items()
    for phase in _PHASES
}
_CASES.update(
    clean=_Case(),
    restored_between=_Case(changes=(("before", _ABSENT), ("between", _REVIEW))),
    restored_after=_Case(changes=(("before", _ABSENT), ("after", _REVIEW))),
    authority_unreachable=_Case(fault="unreachable"),
    duplicate_submission=_Case(fault="duplicate"),
    dropped_decision=_Case(fault="decision"),
    dropped_archive_ack=_Case(fault="archive"),
    corrected_after_commit=_Case(correct_before_archive=True),
    corrected_after_dropped_decision=_Case(fault="decision", correct_before_archive=True),
    corrected_before_dropped_archive_ack=_Case(fault="archive", correct_before_archive=True),
)


def _current(view):
    """Independent application rule for this fixed two-writer review."""
    if set(view["unavailable"]) & {"build", "desk"}:
        return "blocked"
    for writer, claim, position in (("ci", "passed", 3), ("signer", "signed", 1)):
        live = {}
        for i, event in enumerate(view[writer], 1):
            op, value = event.split()
            if op == "-":
                live.pop(int(value.split(":")[1]), None)
            elif value.lstrip("!") == claim:
                live[i] = value
        if live != {position: claim}:
            return "stale"
    return "current"


class _SQL:
    """Detached and atomic arms share the same SQL schema and decision rule."""

    def __init__(self, root, *, compare_revision=False):
        self.compare_revision = compare_revision
        self.authority, self.archive = root / "head", root / "archive"
        with closing(sqlite3.connect(self.authority)) as db:
            db.executescript("""
                CREATE TABLE history(revision INTEGER PRIMARY KEY, data TEXT);
                CREATE TABLE decisions(id TEXT PRIMARY KEY, basis INTEGER, confirmed INTEGER);
                CREATE TABLE writes(revision INTEGER);
                CREATE TRIGGER observe AFTER INSERT ON decisions
                BEGIN INSERT INTO writes SELECT MAX(revision) FROM history; END;
            """)
        with closing(sqlite3.connect(self.archive)) as db:
            db.execute("CREATE TABLE records(id TEXT PRIMARY KEY, basis INTEGER)")

    def publish(self, view):
        with closing(sqlite3.connect(self.authority)) as db, db:
            db.execute("INSERT INTO history(data) VALUES (?)", (json.dumps(asdict(view)),))

    @staticmethod
    def _head(db):
        return db.execute(
            "SELECT revision, data FROM history ORDER BY revision DESC LIMIT 1"
        ).fetchone()

    def read(self):
        with closing(sqlite3.connect(self.authority)) as db:
            return self._head(db)

    def submit(self, detached):
        with closing(sqlite3.connect(self.authority)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM decisions WHERE id=?", (_ID,)).fetchone():
                return "duplicate"
            revision, data = detached if detached is not None else self._head(db)
            # The check and insert share the writer lock. Any publication,
            # even an unrelated change, invalidates the detached read.
            if self.compare_revision:
                current = db.execute("SELECT MAX(revision) FROM history").fetchone()[0]
                if revision != current:
                    return "changed"
            state = _current(json.loads(data))
            if state != "current":
                return state
            db.execute("INSERT INTO decisions VALUES (?, ?, 0)", (_ID, revision))
            return "recorded"

    def outstanding(self):
        with closing(sqlite3.connect(self.authority)) as db:
            row = db.execute("SELECT id, basis FROM decisions WHERE confirmed=0").fetchone()
            return row

    def store(self, record, history):
        if _current(asdict(history[record[1]])) != "current":
            raise RuntimeError("archive received an invalid historical reference")
        with closing(sqlite3.connect(self.archive)) as db, db:
            changed = db.execute("INSERT OR IGNORE INTO records VALUES (?, ?)", record)
            return ("archived" if changed.rowcount else "duplicate"), record

    def confirm(self, ack):
        with closing(sqlite3.connect(self.authority)) as db, db:
            db.execute("UPDATE decisions SET confirmed=1 WHERE id=? AND basis=?", ack)

    def saved(self):
        with closing(sqlite3.connect(self.archive)) as db:
            return db.execute("SELECT id, basis FROM records WHERE id=?", (_ID,)).fetchone()


class _Wire:
    def __init__(self, root):
        self.authority, self.archive = root / "head", root / "archive"
        self.review = dict(
            before=_render(_BEFORE), reviewed=_render(_REVIEW), node="desk", request=_ID
        )
        self.reply = canonical(issue_reply(**self.review)).encode()

    def publish(self, view):
        box = ReplyInbox(self.authority)
        revision = box.checkpoint()["revision"] if self.authority.exists() else 0
        box.publish(_render(view), expected_revision=revision, unavailable=view.unavailable)
        if revision == 0:
            box.register(**self.review, authority="builds", archive="desk")
            with closing(sqlite3.connect(self.authority)) as db:
                db.executescript("""
                    CREATE TABLE writes(revision INTEGER);
                    CREATE TRIGGER observe AFTER UPDATE OF completion ON requests
                    WHEN NEW.completion IS NOT NULL
                    BEGIN INSERT INTO writes SELECT revision FROM checkpoint; END;
                """)

    def submit(self, detached):
        return ReplyInbox(self.authority).deliver(self.reply, request=_ID)["outcome"]

    def outstanding(self):
        box = ReplyInbox(self.authority)
        if not box.unconfirmed()["requests"]:
            return None
        return box.acceptance(_ID)

    def store(self, record, history):
        revision = ReplyInbox(self.authority).status(_ID)["completion"]["revision"]
        response = AcceptanceLog(self.archive).record(
            canonical(record).encode(),
            **self.review,
            **_ROUTE,
            revision=revision,
            accepted=_render(history[revision]),
        )
        return response["outcome"], response["ack"]

    def confirm(self, ack):
        ReplyInbox(self.authority).confirm(canonical(ack).encode(), request=_ID)

    def saved(self):
        return AcceptanceLog(self.archive).get(_ID, **_ROUTE) if self.archive.exists() else None


def _trial(path, method, case):
    path.mkdir()
    pair = (
        _Wire(path)
        if method == "premisewire"
        else _SQL(path, compare_revision=method == "revision_cas")
    )
    history = {}
    calls = Counter(reads=0, submissions=0, archive_calls=0)
    counts = Counter(
        decision_retries=0,
        needless_retries=0,
        duplicate_submissions=0,
        archive_retries=0,
        archive_writes=0,
    )
    decisions, archives = [], []

    def publish(view):
        pair.publish(view)
        history[len(history) + 1] = view

    def submit(changes=()):
        selected = None
        for phase in _PHASES:
            for slot, view in changes:
                if slot == phase:
                    publish(view)
            if (phase == "before" and method in _DETACHED) or (
                phase == "between" and method == "two_reads"
            ):
                selected = pair.read()
                calls["reads"] += 1
        while True:
            calls["submissions"] += 1
            decisions.append(pair.submit(selected))
            if decisions[-1] != "changed":
                return
            # Retry before recovery or any subsequent publication. These
            # finite schedules contain no competing update during the retry.
            counts["revision_conflicts"] += 1
            counts["decision_retries"] += 1
            counts["needless_retries"] += int(case.truth == "eligible")
            selected = pair.read()
            calls["reads"] += 1

    publish(_REVIEW)
    if case.fault == "unreachable":
        # Drop the first attempted exchange before it reaches the authority.
        calls["reads" if method in _DETACHED else "submissions"] += 1
        decisions.append("unreachable")
        counts["decision_retries"] += 1
    submit(case.changes)
    labels = {_REVIEW: "eligible", **{view: label for view, label in _EVENTS.values()}}
    if labels[history[len(history)]] != case.truth:
        raise RuntimeError("script disagrees with first decision label")
    if case.truth == "blocked":
        publish(_REVIEW)
    if case.correct_before_archive:
        publish(_FAIL)
    if case.fault == "duplicate":
        counts["duplicate_submissions"] += 1
        submit()
    elif case.fault == "decision" or decisions[-1] == "blocked":
        counts["decision_retries"] += 1
        counts["needless_retries"] += int(case.truth == "eligible" and decisions[-1] == "blocked")
        submit()

    # Query the durable queue on a fresh connection. A late correction does
    # not invalidate a past acceptance or justify a second decision.
    record = pair.outstanding()
    if record is not None:
        for attempt in range(2):
            outcome, ack = pair.store(record, history)
            archives.append(outcome)
            calls["archive_calls"] += 1
            counts["archive_writes"] += int(outcome == "archived")
            if case.fault == "archive" and not attempt:
                recovered = pair.outstanding()
                if recovered != record:
                    raise RuntimeError("unconfirmed record changed across restart")
                record = recovered
                counts["archive_retries"] += 1
                continue
            pair.confirm(ack)
            break

    with closing(sqlite3.connect(pair.authority)) as db:
        revisions = [r for (r,) in db.execute("SELECT revision FROM writes")]
    at_write = [labels[history[r]] for r in revisions]
    saved = pair.saved()
    basis = None if saved is None else saved["revision"] if method == "premisewire" else saved[1]
    counts.update(
        writes=len(revisions),
        invalid_writes=sum(label != "eligible" for label in at_write),
        stale_writes=sum(label in ("lost", "renewed") for label in at_write),
        blocked_writes=at_write.count("blocked"),
        duplicate_writes=max(0, len(revisions) - 1),
        lost_eligible=int(case.truth in ("eligible", "blocked") and "eligible" not in at_write),
        duplicate_archives=max(0, counts["archive_writes"] - 1),
        historical_archives=int(
            case.correct_before_archive and saved is not None and at_write == ["eligible"]
        ),
        lost_archives=int(bool(revisions) and (saved is None or saved != record)),
        unconfirmed=int(pair.outstanding() is not None),
        round_trips=sum(calls.values()),
    )
    counts.update(calls)
    return counts, dict(
        expected=case.truth,
        decisions=decisions,
        writes_at=revisions,
        archives=archives,
        archived_revision=basis,
        head_at_archive=len(history) if saved else None,
    )


def _recovery_time(root, cls):
    # All four SQL variants have the same recovery path. Start after the
    # correction and lost acknowledgement. Time a fresh queue lookup, verified
    # resubmission to the archive and durable confirmation at the authority.
    samples = []
    history = {1: _REVIEW, 2: _FAIL}
    for i in range(9):
        path = root / f"time-{cls.__name__}-{i}"
        path.mkdir()
        pair = cls(path)
        pair.publish(_REVIEW)
        pair.submit(None)
        pair.publish(_FAIL)
        original = pair.outstanding()
        pair.store(original, history)
        start = perf_counter_ns()
        pending = pair.outstanding()
        found = perf_counter_ns()
        outcome, ack = pair.store(pending, history)
        replayed = perf_counter_ns()
        pair.confirm(ack)
        done = perf_counter_ns()
        if outcome != "duplicate" or pair.saved() != original or pair.outstanding() is not None:
            raise RuntimeError("recovery timing did not reconcile the original record")
        samples.append(
            dict(
                queue=found - start,
                archive=replayed - found,
                confirm=done - replayed,
                total=done - start,
            )
        )
    return {k: round(median(row[k] for row in samples) / 1000, 2) for k in samples[0]}


def benchmark(*, details=False, timing=False):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        summary = {m: Counter() for m in _METHODS}
        rows = {}
        for key, case in _CASES.items():
            rows[key] = {}
            for method in _METHODS:
                counts, trace = _trial(root / f"{key}-{method}", method, case)
                summary[method].update(counts)
                rows[key][method] = trace
        result = dict(
            cases=len(_CASES),
            eligible_initially=sum(c.truth == "eligible" for c in _CASES.values()),
            eligible_ever=sum(c.truth in ("eligible", "blocked") for c in _CASES.values()),
            methods=summary,
        )
        if timing:
            result["median_recovery_us"] = {
                "sql": _recovery_time(root, _SQL),
                "premisewire": _recovery_time(root, _Wire),
            }
        if details:
            result["details"] = rows
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true")
    parser.add_argument(
        "--timing", action="store_true", help="include median recovery time over nine runs"
    )
    args = parser.parse_args()
    print(canonical(benchmark(details=args.details, timing=args.timing)))
