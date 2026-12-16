"""Compare fields and publication revisions at the instant an answer commits."""

import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import WireError, canonical
from premisewire.clarify import Clarification, clarification_reply
from premisewire.pilot_demo import demo_plan
from premisewire.tracked import TrackedTurnStore
from premisewire.turns import TurnStore

_METHODS = ("external", "outside", "global_sql", "case_sql", "tracked")
_KEY = dict(session="desk", turn="first")


@dataclass(frozen=True)
class _Change:
    phase: str
    source: str = "b"
    # Ordered deliveries. The highest version is authoritative regardless of arrival order.
    notices: tuple[tuple[str, int, str | None], ...] = ()
    lagging_reader: bool = False


_NEW = (("parcel", 2, "c"),)
_OTHER = (("other", 2, "c"),)
_DOWN = (("parcel", 2, None),)
_CASES = {
    "clean": _Change("none"),
    "before_claim": _Change("before", "c", _NEW),
    "during_load": _Change("load", "c", _NEW),
    "after_sample": _Change("sample", "c", _NEW),
    "before_commit": _Change("gap", "c", _NEW),
    "after_commit": _Change("after", "c", _NEW),
    "missed_but_visible": _Change("load", "c"),
    "missed_in_gap": _Change("gap", "c"),
    "lagging_reader": _Change("load", "c", _NEW, True),
    "both_missed": _Change("load", "c", (), True),
    "unavailable_before": _Change("before", notices=_DOWN),
    "unavailable_in_gap": _Change("gap", notices=_DOWN),
    "unrelated_before": _Change("before", notices=_OTHER),
    "unrelated_in_gap": _Change("gap", notices=_OTHER),
    "duplicate": _Change("gap", notices=(("parcel", 1, "b"),)),
    "identical_new_revision": _Change("gap", notices=(("parcel", 2, "b"),)),
    "restored": _Change("gap", notices=(*_NEW, ("parcel", 3, "b"))),
    "out_of_order": _Change("gap", "c", (("parcel", 3, "c"), ("parcel", 2, "b"))),
}


def _truth(change):
    # Compute reference labels from the script, independently of any host response.
    notices = () if change.phase == "after" else change.notices
    rev, pin = 1, "b"
    for case, version, value in notices:
        if case == "parcel" and version > rev:
            rev, pin = version, value
    return dict(
        source="b" if change.phase == "after" else change.source,
        published=pin,
        revision=rev,
        after=change.source,
    )


def _gate(db, method):
    revision, pin = db.execute("SELECT revision, pin FROM heads WHERE id='parcel'").fetchone()
    if pin is None:
        return "unavailable"
    if method == "global_sql":
        # Two monotone counters start at 1. Any accepted advance changes their sum.
        total = db.execute("SELECT SUM(revision) FROM heads").fetchone()[0]
        return None if total == 2 else "superseded"
    return None if revision == 1 else "superseded"


def _control(db, method, finish, advance):
    # These single-request SQL controls have a fixed case and known opening revision.
    db.execute("BEGIN IMMEDIATE")
    stop = _gate(db, method)
    db.execute("INSERT INTO decision VALUES (?)", (stop or "claimed",))
    db.commit()
    if stop:
        return dict(outcome=stop, answer=None)
    result = finish()
    if method == "outside":
        stop = _gate(db, method)
    advance("gap")
    db.execute("BEGIN IMMEDIATE")
    if method != "outside":
        stop = _gate(db, method)
    if stop and result["outcome"] == "answered":
        result = dict(outcome=stop, answer=None)
    db.execute("UPDATE decision SET outcome=?", (result["outcome"],))
    db.commit()
    return result


def _run(db, path, method, change, a, b, c):
    pins = {"b": b["fingerprint"], "c": c["fingerprint"], None: None}
    opts = dict(
        case_id="parcel",
        mode="direct",
        anchor="receipt",
        baseline=a["fingerprint"],
        observed=pins["b"],
        turn="first",
    )
    handle = Clarification(**opts)
    wire = canonical(clarification_reply(handle.question, "receipt"))
    tracked = method == "tracked"
    host = None
    if method in ("external", "tracked"):
        host = (TrackedTurnStore if tracked else TurnStore).create(path, clock=lambda: 100)
        if tracked:
            for case in ("parcel", "other"):
                host.publish(case_id=case, revision=1, fingerprint=pins["b"])
        question = host.issue(
            **opts,
            session="desk",
            grant="receipt",
            expires_at=200,
            **({"revision": 1} if tracked else {}),
        )
        if question != handle.question:
            raise ValueError("different question")
    else:
        db.execute("CREATE TABLE decision(outcome TEXT)")
        db.execute("CREATE TABLE heads(id TEXT PRIMARY KEY, revision INTEGER, pin TEXT)")
        db.executemany(
            "INSERT INTO heads VALUES (?,1,?)", [(case, pins["b"]) for case in ("parcel", "other")]
        )

    source = "b"
    sampled = None
    calls = []
    rejected = 0

    def advance(phase):
        nonlocal source, rejected
        if change.phase != phase:
            return
        source = change.source
        for case, n, pin in change.notices:
            if tracked:
                try:
                    host.publish(case_id=case, revision=n, fingerprint=pins[pin])
                except WireError as exc:
                    if "stale evidence revision" not in str(exc):
                        raise
                    rejected += 1
            elif method != "external":
                prior = db.execute("SELECT revision FROM heads WHERE id=?", (case,)).fetchone()[0]
                if n < prior:
                    rejected += 1
                elif n > prior:
                    db.execute("UPDATE heads SET revision=?,pin=? WHERE id=?", (n, pins[pin], case))

    def load():
        calls.append("load")
        advance("load")
        return a, b  # The opening pair is cached. Only latest() samples the source.

    def latest():
        nonlocal sampled
        calls.append("latest")
        sampled = "b" if change.lagging_reader else source
        advance("sample")
        if host:
            # There is no separate version read between this observation and the write.
            advance("gap")
        return pins[sampled]

    advance("before")
    readers = dict(confirmed="receipt", load=load, latest=latest)
    if host:
        result = host.finish(wire, **_KEY, **readers)
        stored = host.status(**_KEY)["state"]
    else:

        def finish():
            return handle.finish(wire, state="active", grant="receipt", **readers)

        result = _control(db, method, finish, advance)
        stored = db.execute("SELECT outcome FROM decision").fetchone()[0]
    truth = _truth(change)
    if stored != result["outcome"] or source != truth["source"]:
        raise ValueError("wrong commit or missed scheduled change")
    if method != "external":
        if tracked:
            head = host.head(case_id="parcel")
            actual = head["revision"], head["fingerprint"]
        else:
            actual = db.execute("SELECT revision, pin FROM heads WHERE id='parcel'").fetchone()
        if actual != (truth["revision"], pins[truth["published"]]):
            raise ValueError("unexpected committed publication")
    advance("after")
    if source != truth["after"] or (host and host.status(**_KEY)["state"] != stored):
        raise ValueError("post-commit change rewrote history")
    answered = result["outcome"] == "answered"
    if result["answer"] != ({"receipt_current": True} if answered else None):
        raise ValueError("unexpected receipt projection")
    return dict(**result, calls=calls, sampled=sampled, rejected=rejected)


def benchmark(*, details=False):
    """Use one scripted update per request. Counts describe schedules, not user rates."""
    cases = {item["id"]: item for item in demo_plan()["cases"]}
    x, y = cases["run-02-1"], cases["run-02-2"]
    a, b, c = x["before"], x["after"], y["after"]
    if not (
        b == y["before"]
        and a["receipt"] == b["receipt"] != c["receipt"]
        and b["status"] == c["status"] == "supported"
    ):
        raise ValueError("expected a changed receipt on a passing run")
    totals = {method: Counter() for method in _METHODS}
    rows = {}
    with TemporaryDirectory() as root:
        for name, change in _CASES.items():
            truth = _truth(change)
            rows[name] = dict(
                phase=change.phase, notices=[list(n) for n in change.notices], **truth, methods={}
            )
            same = truth["source"] == "b"
            valid = truth["revision"] == 1
            for method, counts in totals.items():
                path = Path(root) / f"{name}-{method}.db"
                with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
                    row = _run(db, path, method, change, a, b, c)
                rows[name]["methods"][method] = row
                emitted = row["answer"] is not None
                matching_pin = same and truth["published"] == "b"
                counts.update(
                    answers=emitted,
                    stale=emitted and not same,
                    revision_misses=emitted and not valid,
                    avoidable_retries=not emitted and same and valid,
                    same_pin_retries=not emitted and not valid and matching_pin,
                    loads=row["calls"].count("load"),
                    samples=row["calls"].count("latest"),
                    changed_after=emitted and same and truth["after"] != "b",
                )
    report = dict(cases=len(rows), methods=totals)
    if details:
        report["details"] = rows
    return report
