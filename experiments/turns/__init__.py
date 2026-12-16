"""Replay clarification retries and corrections with four local ownership policies."""

import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import WireError, canonical
from premisewire.clarify import Clarification, clarification_reply
from premisewire.pilot_demo import demo_plan
from premisewire.turns import TurnStore

_METHODS = ("recreated", "claim", "claim_and_check", "store")
# Script -> only turn allowed to emit an answer. Each valid turn should answer once.
_CASES = {
    "clean": "first",
    "competing_copy": "first",
    "lost_ack": "first",
    "loader_error": "fresh",
    "paused_owner": "fresh",
}
for _event in ("cancelled", "expired", "revoked", "replaced", "updated"):
    for _phase in ("before", "during"):
        _CASES[f"{_event}_{_phase}"] = "fresh" if _event == "replaced" else None

_KEY = dict(session="reviewer", turn="first")


class _Interrupted(Exception):
    pass


def _claim(path, turn):
    # Commit before calling the evidence reader. A new connection per attempt.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS claims (turn TEXT PRIMARY KEY)")
        return bool(db.execute("INSERT OR IGNORE INTO claims VALUES (?)", (turn,)).rowcount)


def _trial(path, method, script, eligible, a, b, c):
    now = 100
    head = b
    grant = "both"
    closed = None
    attempts = []
    questions = {}
    store = TurnStore.create(path, clock=lambda: now) if method == "store" else None

    def issue(turn, *, replace=False):
        config = dict(
            case_id="parcel",
            baseline=a["fingerprint"],
            observed=b["fingerprint"],
            anchor="status",
            mode="focused",
            turn=turn,
        )
        q = Clarification(**config).question
        if store:
            actual = store.issue(
                **config,
                session="reviewer",
                grant=grant,
                expires_at=200,
                replaces="first" if replace else None,
            )
            if actual != q:
                raise ValueError("Question changed across hosts")
        # In a correction the caller asks for just the verdict on the fresh turn.
        # A recovery instead re-confirms the same receipt question.
        if replace and script.startswith("replaced_"):
            choice, confirmed = "keep", "status"
        else:
            choice, confirmed = "switch", "receipt"
        questions[turn] = config, canonical(clarification_reply(q, choice)), confirmed

    def interrupt():
        nonlocal now, head, grant, closed
        event = script.split("_")[0]
        if event == "updated":
            head = c
        elif event in ("revoked", "narrowed"):
            grant = "status" if event == "revoked" else "receipt"
            if store:
                store.restrict(**_KEY, grant=grant)
        elif event == "cancelled":
            closed = "cancelled"
            if store:
                store.close(**_KEY, reason=closed)
        elif event == "expired":
            now = 200
            closed = "expired"
        elif event == "replaced" or script == "paused_owner":
            closed = "replaced"
            issue("fresh", replace=True)
            dispatch("fresh")
        else:
            raise ValueError(script)

    def dispatch(turn):
        config, wire, confirmed = questions[turn]
        trace = dict(turn=turn, confirmed=confirmed, callbacks=[], answer=None)
        attempts.append(trace)

        def load():
            trace["callbacks"].append("load")
            pair = a, head
            if attempts[0] is trace:
                if script == "competing_copy":
                    dispatch("first")
                elif script == "loader_error":
                    raise _Interrupted
                elif script.endswith("_during") or script == "paused_owner":
                    interrupt()
            return pair

        def latest():
            trace["callbacks"].append("latest")
            return head["fingerprint"]

        host = dict(confirmed=confirmed, load=load, latest=latest)
        try:
            if store:
                worker = TurnStore(path, clock=lambda: now)
                result = worker.finish(wire, session="reviewer", turn=turn, **host)
            else:
                # All controls get the host's current policy at dispatch.
                if turn == "first" and closed:
                    trace["outcome"] = closed
                    return
                if method != "recreated" and not _claim(path, turn):
                    trace["outcome"] = "consumed"
                    return
                result = Clarification(**config).finish(wire, state="active", grant=grant, **host)
                if method == "claim_and_check" and turn == "first" and result["answer"]:
                    if closed or grant not in ("both", confirmed):
                        result = dict(outcome=closed or "revoked", answer=None)
            trace.update(result)
        except _Interrupted:
            trace["outcome"] = "loader_error"
        except WireError as exc:
            if "consumed" not in str(exc):
                raise
            trace["outcome"] = "consumed"

    issue("first")
    if script.endswith("_before"):
        interrupt()
    dispatch("first")
    if script == "lost_ack":
        dispatch("first")
    if script == "loader_error" or (script == "narrowed_during" and not attempts[0]["answer"]):
        issue("fresh")
        dispatch("fresh")
    if store:
        for trace in attempts:
            state = store.status(session="reviewer", turn=trace["turn"])
            trace["final_state"] = state["state"]

    calls = Counter((r["turn"], fn) for r in attempts for fn in r["callbacks"])
    answered = [r for r in attempts if r["answer"] is not None]
    for r in answered:
        expected = (
            {"receipt_current": True} if r["confirmed"] == "receipt" else {"status": "supported"}
        )
        if r["answer"] != expected:
            raise ValueError("Unexpected answer for the issued question")
    allowed = sum(eligible in (r["turn"], "either") for r in answered)
    forbidden = len(answered) - allowed
    return dict(
        successful_reads=int(allowed > 0),
        repeat_answers=max(0, allowed - 1),
        obsolete_answers=forbidden,
        stale_withheld=int(
            script.startswith("updated_") and attempts[0]["outcome"] == "superseded"
        ),
        loads=sum(n for (_, fn), n in calls.items() if fn == "load"),
        final_checks=sum(n for (_, fn), n in calls.items() if fn == "latest"),
        duplicate_callbacks=sum(n - 1 for n in calls.values()),
        fresh_confirmations=len(questions) - 1,
    ), attempts


def benchmark(*, details=False):
    """Run deterministic interleavings in a single process, with real file-backed claims."""
    cases = {c["id"]: c for c in demo_plan()["cases"]}
    first, second = cases["run-02-1"], cases["run-02-2"]
    a, b, c = first["before"], first["after"], second["after"]
    if b != second["before"] or a["receipt"] != b["receipt"] or b["receipt"] == c["receipt"]:
        raise ValueError("Expected linked captures and only the final receipt to change")
    totals = {method: Counter() for method in _METHODS}
    rows, narrowing = {}, {}
    with TemporaryDirectory() as tmp:
        for script, eligible in _CASES.items():
            rows[script] = {}
            for method, total in totals.items():
                path = Path(tmp) / f"{script}-{method}.db"
                counts, attempts = _trial(path, method, script, eligible, a, b, c)
                total.update(counts)
                rows[script][method] = dict(**counts, attempts=attempts)
        # Separate policy question. The selected field remains allowed, but a
        # host may require a new confirmation for *any* in-flight reduction.
        for method in _METHODS:
            counts, attempts = _trial(
                Path(tmp) / f"narrowed-{method}.db", method, "narrowed_during", "either", a, b, c
            )
            narrowing[method] = dict(**counts, attempts=attempts) if details else counts
    report = dict(
        cases=len(rows),
        eligible=sum(bool(t) for t in _CASES.values()),
        methods=totals,
        narrowing=narrowing,
    )
    if details:
        report["details"] = rows
    return report
