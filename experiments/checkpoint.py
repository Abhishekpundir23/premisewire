"""Compare receipt checks and independently supplied minimum histories, offline.

Run python -m experiments.checkpoint [--details] [--timing]. Each row is a
scripted publication schedule, not an independent production observation.
"""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from premisewire import ReplyInbox, canonical, issue_checkpoint, issue_reply

_ID = "desk-1"
_GUARDS = ("snapshot", "network", "dependencies", "inputs")
_METHODS = ("local", *_GUARDS, "application")


@dataclass(frozen=True)
class _View:
    ci: tuple = ("+ passed", "- ci:1", "+ passed")
    log: tuple = ()
    signer: tuple = ("+ signed",)
    editor: tuple = ("+ published",)
    unavailable: tuple = ()


_REVIEW = _View()
_BEFORE = replace(_REVIEW, ci=("+ passed",))
_FAIL = replace(_REVIEW, ci=(*_REVIEW.ci, "- ci:3", "+ !passed"))
_RENEW = replace(_REVIEW, ci=(*_REVIEW.ci, "- ci:3", "+ passed"))
_REVOKE = replace(_REVIEW, signer=("+ signed", "- signer:1", "+ !signed"))
_NOTE = replace(_REVIEW, ci=(*_REVIEW.ci, "+ note"))
_TWO = replace(_NOTE, ci=(*_NOTE.ci, "+ note"))
_LOG = replace(_REVIEW, log=("+ memo",))
_DOCS = replace(_REVIEW, editor=("+ published", "- editor:1"))
_BOTH = replace(_NOTE, editor=_DOCS.editor)
_ABSENT = replace(_REVIEW, unavailable=("build",))
_NO_DOCS = replace(_REVIEW, unavailable=("docs",))
_FORK = replace(_REVIEW, ci=(*_REVIEW.ci, "+ retry"))
_LONG_FORK = replace(_FORK, ci=(*_FORK.ci, "+ note"))
_OTHER_DOCS = replace(_REVIEW, editor=("+ published", "+ typo"))

# (authority read, recipient view, answer key) per attempt. "eligible" means
# the active supporting observations are unchanged, required sources are
# present, and there is no known fork of a relevant writer. It does not mean
# the desk has enough information to prove this without waiting.
_OK = (_REVIEW, _REVIEW, "eligible")
_CASES = {
    "aligned": [_OK],
    "lost_build": [(_FAIL, _REVIEW, "lost"), (_FAIL, _FAIL, "lost")],
    "revoked_signature": [(_REVOKE, _REVIEW, "lost"), (_REVOKE, _REVOKE, "lost")],
    "new_positive_evidence": [(_RENEW, _REVIEW, "renewed"), (_RENEW, _RENEW, "renewed")],
    "desk_already_saw_loss": [(_REVIEW, _FAIL, "lost")],
    "same_writer_note": [(_NOTE, _REVIEW, "eligible"), (_NOTE, _NOTE, "eligible")],
    "memo_only_writer": [(_LOG, _REVIEW, "eligible"), (_LOG, _LOG, "eligible")],
    "unrelated_writer": [(_DOCS, _REVIEW, "eligible"), (_DOCS, _DOCS, "eligible")],
    "partial_catchup": [
        (_TWO, _REVIEW, "eligible"),
        (_TWO, _NOTE, "eligible"),
        (_TWO, _TWO, "eligible"),
    ],
    "desk_ahead": [(_REVIEW, _NOTE, "eligible")],
    "desk_ahead_unrelated": [(_REVIEW, _DOCS, "eligible")],
    "authority_catches_up": [(_NOTE, _TWO, "eligible"), (_TWO, _TWO, "eligible")],
    "crossed_updates": [
        (_DOCS, _NOTE, "eligible"),
        (_DOCS, _BOTH, "eligible"),
        (_BOTH, _BOTH, "eligible"),
    ],
    "equal_length_fork": [(_NOTE, _FORK, "fork")],
    "longer_fork": [(_NOTE, _LONG_FORK, "fork")],
    "unrelated_fork": [(_DOCS, _OTHER_DOCS, "eligible")],
    "recipient_outage": [(_REVIEW, _ABSENT, "blocked"), _OK],
    "authority_outage": [(_ABSENT, _REVIEW, "blocked"), _OK],
    "staggered_recovery": [(_ABSENT, _ABSENT, "blocked"), (_REVIEW, _ABSENT, "blocked"), _OK],
    "unrelated_outage": [(_NO_DOCS, _REVIEW, "eligible"), _OK],
    "outage_then_loss": [
        (_ABSENT, _REVIEW, "blocked"),
        (_FAIL, _REVIEW, "lost"),
        (_FAIL, _FAIL, "lost"),
    ],
}
# The independent authority advances after it has supplied its old answer.
_LATE = {"after_read": [(_REVIEW, _REVIEW, "lost")]}


def _render(view):
    def events(writer):
        return "".join(
            f'{writer}:{i} {op} "report {i}"\n' for i, op in enumerate(getattr(view, writer), 1)
        )

    return f"""network 1 delivery
node build passed
wire 1 checks
source ci passed note retry
source log memo
{events("ci")}{events("log")}node desk ship
use build as verified
wire 1 signoff
source signer signed
rule allow ship <- verified & signed
rule failed !ship <- !verified
rule revoked !ship <- !signed
{events("signer")}node docs published
wire 1 guides
source editor published typo
{events("editor")}"""


def _notice(path):
    sender = ReplyInbox(path)
    before, review = _render(_BEFORE), _render(_REVIEW)
    sender.publish(review, expected_revision=0)
    sender.register(before, review, "desk", request=_ID, notify="desk")
    sender.deliver(issue_reply(before, review, "desk", request=_ID), request=_ID)
    return canonical(sender.prepare_notice(_ID)["notice"]).encode()


# Fixed-workflow comparator. The table, serialization, prefix checks, local
# decision and effect do not call the language implementation. Both hosts know
# the two writers able to affect shipping and their immutable event format.
def _encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def _tip(events):
    return [len(events), sha256(_encode(events)).hexdigest()]


def _offline(view):
    return bool({"build", "desk"}.intersection(view.unavailable))


def _active(events, atom):
    live = {}
    for i, event in enumerate(events, 1):
        op, value = event.split()
        if op == "-":
            del live[int(value.split(":")[1])]
        elif value.lstrip("!") == atom:
            live[i] = value
    return live


def _application(path, packet):
    tip = json.loads(packet)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        local = _View(**json.loads(db.execute("SELECT data FROM head").fetchone()[0]))
        if tip["offline"] or _offline(local):
            return "unavailable", "held"
        for writer in ("ci", "signer"):
            stream = getattr(local, writer)
            length, digest = tip[writer]
            if length > len(stream):
                return "behind", "held"
            if _tip(stream[:length])[1] != digest:
                return "fork", "held"
        if _active(local.ci, "passed") != {3: "passed"} or _active(local.signer, "signed") != {
            1: "signed"
        }:
            return "ready", "stale"
        db.execute("INSERT INTO effects VALUES (?)", (_ID,))
        return "ready", "recorded"


def _packet(method, authority, *, epoch=None):
    if method == "local":
        return b""
    if method == "application":
        return _encode(
            {
                "ci": _tip(authority.ci),
                "signer": _tip(authority.signer),
                "offline": _offline(authority),
            }
        )
    pin = issue_checkpoint(
        _render(authority), "desk", scope=method, unavailable=authority.unavailable, epoch=epoch
    )
    return canonical(pin).encode()


def _setup(path, method, *, ordered=False):
    if method != "application":
        box = ReplyInbox(path)
        box.publish(_render(_REVIEW), expected_revision=0)
        box.register(
            _render(_BEFORE),
            _render(_REVIEW),
            "desk",
            request=_ID,
            receive="desk",
            guard=None if method == "local" else method,
            ordered=ordered,
        )
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE effects(request TEXT PRIMARY KEY)")
        if method == "application":
            db.execute("CREATE TABLE head(data BLOB)")
        else:
            db.execute("""CREATE TRIGGER observe AFTER UPDATE OF completion ON requests
                          WHEN NEW.completion IS NOT NULL
                          BEGIN INSERT INTO effects VALUES (NEW.request); END""")


def _publish(path, method, view):
    if method == "application":
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("DELETE FROM head")
            db.execute("INSERT INTO head VALUES (?)", (_encode(asdict(view)),))
    else:
        box = ReplyInbox(path)
        box.publish(
            _render(view),
            expected_revision=box.checkpoint()["revision"],
            unavailable=view.unavailable,
        )


def _deliver(path, method, packet, notice):
    if method == "application":
        return _application(path, packet)
    result = ReplyInbox(path).receive_notice(notice, request=_ID, checkpoint=packet or None)
    if (result["ack"] is not None) != (result["outcome"] in ("recorded", "duplicate")):
        raise RuntimeError("unexpected acknowledgement")
    return result.get("gate", {}).get("state", "local"), result["outcome"]


def _ahead(authority, local):
    return (
        authority != local
        and authority.unavailable == local.unavailable
        and all(
            getattr(local, k)[: len(getattr(authority, k))] == getattr(authority, k)
            for k in ("ci", "signer", "log", "editor")
        )
    )


def _trial(path, method, schedule, notice, late):
    _setup(path, method)
    trace = []
    totals = Counter(
        writes=0,
        stale_writes=0,
        lost_support_writes=0,
        blocked_writes=0,
        fork_writes=0,
        unnecessary_first=0,
        unnecessary_recovery=0,
        unnecessary_ahead=0,
        missed_eligible=0,
        resumed=0,
        publication_steps=0,
        first_bytes=0,
        total_bytes=0,
        attempts=0,
    )
    valid = False
    for step, (authority, local, truth) in enumerate(schedule):
        _publish(path, method, local)
        packet = _packet(method, authority)
        if late:
            # A new answer is issued, but misses the read boundary. The
            # receiving transaction still has only the previous packet.
            newer = _packet(method, _FAIL)
            if method != "local" and newer == packet:
                raise RuntimeError("correction did not change the authority's answer")
        gate, outcome = _deliver(path, method, packet, notice)
        with closing(sqlite3.connect(path)) as db:
            written = db.execute("SELECT request FROM effects").fetchall()
        if written != ([(_ID,)] if outcome == "recorded" else []):
            raise RuntimeError("recipient write disagrees with reported decision")
        trace.append(dict(gate=gate, outcome=outcome, expected=truth, bytes=len(packet)))
        totals["attempts"] += 1
        totals["total_bytes"] += len(packet)
        if step == 0:
            totals["first_bytes"] += len(packet)
        if written:
            totals["writes"] += 1
            totals["stale_writes"] += int(truth in ("lost", "renewed"))
            totals["lost_support_writes"] += int(truth == "lost")
            totals["blocked_writes"] += int(truth == "blocked")
            totals["fork_writes"] += int(truth == "fork")
            valid = truth == "eligible"
            if valid:
                totals["resumed"] += int(step > 0)
                totals["publication_steps"] += step
            break
        if truth == "eligible":
            totals["unnecessary_first" if step == 0 else "unnecessary_recovery"] += 1
            totals["unnecessary_ahead"] += int(_ahead(authority, local))
    totals["missed_eligible"] = int(any(t == "eligible" for _, _, t in schedule) and not valid)
    return totals, trace


def _panel(root, schedules, notice, *, details=False, late=False):
    summary = {k: Counter() for k in _METHODS}
    rows = {}
    for case, schedule in schedules.items():
        rows[case] = {}
        for method in _METHODS:
            totals, trace = _trial(root / f"{case}-{method}", method, schedule, notice, late)
            summary[method].update(totals)
            rows[case][method] = trace
    result = {
        "cases": len(schedules),
        "eligible_first": sum(s[0][2] == "eligible" for s in schedules.values()),
        "ahead_first": sum(s[0][2] == "eligible" and _ahead(*s[0][:2]) for s in schedules.values()),
        "eligible_ever": sum(any(t == "eligible" for _, _, t in s) for s in schedules.values()),
        "methods": summary,
    }
    if details:
        result["details"] = rows
    return result


def _arrivals(path, scope, notice, changed, recovery, ordered):
    """Issue two authentic answers, then deliver them in reverse order."""
    _setup(path, scope, ordered=ordered)
    older = _packet(scope, _REVIEW, epoch=1 if ordered else None)
    newer = _packet(scope, changed, epoch=2 if ordered else None)
    trace = []
    writes = 0
    for number in (2, 1, 3):
        if number == 3:
            _publish(path, scope, recovery)
            packet = _packet(scope, recovery, epoch=3 if ordered else None)
        else:
            packet = newer if number == 2 else older
            if ReplyInbox(path).checkpoint()["revision"] != 1:
                raise RuntimeError("recipient moved between the two authority reads")
        # Each call reopens the recipient file, including after the first hold.
        gate, outcome = _deliver(path, scope, packet, notice)
        with closing(sqlite3.connect(path)) as db:
            count = db.execute("SELECT count(*) FROM effects").fetchone()[0]
        if count - writes != int(outcome == "recorded"):
            raise RuntimeError("retry outcome disagrees with committed effect")
        trace.append(
            dict(read=number, gate=gate, outcome=outcome, bytes=len(packet), writes=count - writes)
        )
        writes = count
    return trace


def _reordered(root, notice, details):
    cases = {"loss": (_FAIL, _FAIL), "outage": (_ABSENT, _REVIEW)}
    totals = {"per_call": Counter(), "ordered": Counter()}
    rows = {}
    for name, (changed, recovery) in cases.items():
        rows[name] = {}
        for scope in _GUARDS:
            rows[name][scope] = {}
            for method, counts in totals.items():
                path = root / f"retry-{name}-{scope}-{method}"
                trace = _arrivals(path, scope, notice, changed, recovery, method == "ordered")
                rows[name][scope][method] = trace
                first, retry, final = trace
                counts.update(
                    trials=1,
                    first_held=int(first["outcome"] == "held"),
                    older_held=int(retry["outcome"] == "held"),
                    older_writes=retry["writes"],
                    stale_writes=int(name == "loss") * (first["writes"] + retry["writes"]),
                    blocked_writes=int(name == "outage") * (first["writes"] + retry["writes"]),
                    recovery_stale=int(final["outcome"] == "stale"),
                    recovery_duplicates=int(final["outcome"] == "duplicate"),
                    recovery_writes=final["writes"],
                    total_bytes=sum(r["bytes"] for r in trace),
                )
    result = {"cases": len(cases), "scopes": len(_GUARDS), "methods": totals}
    if details:
        result["details"] = rows
    return result


def _timings(root, notice):
    # Replay an outage that every method really does block, then restore.
    # Exclude database setup, transport and the query observing the effect.
    medians = {}
    for method in _METHODS:
        samples = []
        for i in range(9):
            path = root / f"time-{method}-{i}"
            _setup(path, method)
            _publish(path, method, _ABSENT)
            start = perf_counter_ns()
            pin = _packet(method, _REVIEW)
            issued = perf_counter_ns()
            _, first = _deliver(path, method, pin, notice)
            waiting = perf_counter_ns()
            _publish(path, method, _REVIEW)
            restored = perf_counter_ns()
            fresh = _packet(method, _REVIEW)
            ready = perf_counter_ns()
            _, second = _deliver(path, method, fresh, notice)
            end = perf_counter_ns()
            if first not in ("blocked", "held") or second != "recorded":
                raise RuntimeError("timing comparison did not observe a recovery")
            samples.append(
                {
                    "issue": 0 if method == "local" else issued - start,
                    "hold": waiting - issued,
                    "publish": restored - waiting,
                    "record": end - ready,
                    "resume": end - waiting,
                }
            )
        medians[method] = {
            key: round(median(s[key] for s in samples) / 1000, 2) for key in samples[0]
        }
    return medians


def benchmark(*, details=False, timing=False):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        notice = _notice(root / "sender")
        result = {
            "notice_bytes": len(notice),
            "synchronized": _panel(root, _CASES, notice, details=details),
            "after_read": _panel(root, _LATE, notice, details=details, late=True),
            "reordered": _reordered(root, notice, details),
        }
        if timing:
            result["median_us"] = _timings(root, notice)
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--timing", action="store_true", help="include median of nine outage runs")
    args = parser.parse_args()
    print(canonical(benchmark(details=args.details, timing=args.timing)))
