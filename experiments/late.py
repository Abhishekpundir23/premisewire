"""Measure delayed recommendations on the five-agent release network.

Run from the checkout with PYTHONPATH=src python3 -m experiments.late.
All comparisons assume a host knows the latest snapshot and any outage.
"""

from collections import Counter, defaultdict
from itertools import product

from premisewire import WireError, canonical, issue_reply, verify_reply

from .network import _SCOPE, _active_ids, _queue, _render, _replay

# Each local writer's append-only log uses one-based integers for withdrawals.
_BASE = {
    "build": ("built",),
    "qa": ("tested",),
    "release": ("signed",),
    "coord": (),
    "docs": ("published",),
}
_BEFORE = _render(_BASE)
_INITIAL, _ = _replay(_BASE)
_FIRST = ((), (1,), (1, "built"), (1, "!built"), ("!built",))
_SECOND = ("none", "note", "temporary", "pass", "fail", "dispute")
_LOCAL = ({}, {"qa": (1,)}, {"release": (1, "signed")})
_OFFLINE = (("build",), ("qa",), ("qa", "release"), ("docs",))


def _append(logs, changes):
    return {k: history + changes.get(k, ()) for k, history in logs.items()}


def _changes(reviewed, mode):
    if mode == "none":
        return ()
    if mode == "note":
        return ("note",)
    if mode == "temporary":
        return ("!built", len(reviewed["build"]) + 1)
    # Replace every live report, including both signs of a disputed result.
    replacement = {"pass": ("built",), "fail": ("!built",), "dispute": ("built", "!built")}
    active = _replay(reviewed)[0]["build"]
    return (*sorted(active), *replacement[mode])


def _flights():
    for first, second, local in product(_FIRST, _SECOND, _LOCAL):
        reviewed = _append(_BASE, {"build": first})
        latest = _append(reviewed, {"build": _changes(reviewed, second), **local})
        yield reviewed, latest


def _outages():
    for first, missing in product(_FIRST, _OFFLINE):
        reviewed = _append(_BASE, {"build": first})
        # One recovery leaves the log alone. On the other, each returning
        # writer supplies a fresh affirmative report.
        new = {k: _changes(reviewed, "pass") if k == "build" else (1, *_BASE[k]) for k in missing}
        yield reviewed, missing, _append(reviewed, new)


def _action(node, live, status):
    if status is None:
        return "request"
    if status == "supported":
        same = all(live[k] == _INITIAL[k] for k in _SCOPE[node])
        return "keep" if same else "refresh"
    return "withdraw" if status == "refuted" else "pause"


def _measure(reply, node, request, reviewed, latest, missing=()):
    source, tip = _render(reviewed), _render(latest)
    wire = canonical(reply).encode()
    delivery = verify_reply(
        wire,
        node,
        request=request,
        before=_BEFORE,
        reviewed=source,
        latest=tip,
        unavailable=missing,
    )
    # Independent answer key: replay all assertions, apply a truth table and
    # compare the live facts for a fixed set of ancestors of this target.
    old, start = _replay(reviewed)
    new, end = _replay(latest)
    absent = _SCOPE[node].intersection(missing)
    changed = {k for k in _SCOPE[node] if old[k] != new[k]}
    status = None if absent else end[node]
    issued = _action(node, old, start[node])
    required = _action(node, new, status)
    blocked = bool(absent)
    stale = not blocked and bool(changed)
    current = not blocked and not stale
    positive = start[node] == "supported"
    expected = {
        "state": "blocked" if blocked else "stale" if stale else "current",
        "current": current,
        "reviewed_status": start[node],
        "latest_status": status,
        "issued_action": issued,
        "required_action": required,
        "same_action": issued == required,
        "same_snapshot": reviewed == latest and not missing,
        "origins": sorted(changed | absent),
        "missing": sorted(absent),
    }
    if any(delivery[k] != v for k, v in expected.items()):
        raise RuntimeError(f"delivery disagrees with replay for {node}, {request}")

    # Strong conventional reader: compare live relevant writer-local event
    # numbers and propagate changes down a separate map of direct dependencies.
    edited = {k for k in reviewed if _active_ids(reviewed[k]) != _active_ids(latest[k])}
    flagged = _queue(edited.union(missing))
    if (node in flagged) == current:
        raise RuntimeError(f"active-ID queue disagrees for {node}, {request}")
    hold = {
        "snapshot": blocked or reviewed != latest or bool(missing),
        "action": blocked or issued != required,
        "active_ids": node in flagged,
        "premisewire": not delivery["current"],
    }
    scores = {
        name: Counter(
            rechecks=int(stop),
            missed_stale=int(stale and not stop),
            missed_stale_positive=int(stale and positive and not stop),
            missed_changed_verdict=int(stale and start[node] != status and not stop),
            missed_lost_support=int(stale and positive and status != "supported" and not stop),
            missed_blocked=int(blocked and not stop),
            unnecessary=int(current and stop),
        )
        for name, stop in hold.items()
    }
    scores["cases"] = Counter(
        replies=1,
        current=int(current),
        stale=int(stale),
        blocked=int(blocked),
        stale_positive=int(stale and positive),
        stale_positive_now_unsupported=int(stale and positive and status != "supported"),
        stale_same_verdict=int(stale and start[node] == status),
        stale_same_action=int(stale and issued == required),
    )
    # Compact JSON without transport framing. The action-only envelope omits
    # all evidence commitments. These are message sizes, not end-to-end costs.
    bare = {"action": issued, "node": node, "request": request}
    scores["bytes"] = Counter(
        reply=len(wire),
        bare_action=len(canonical(bare).encode()),
        trusted_sources_uncached=sum(len(doc.encode()) for doc in (_BEFORE, source, tip)),
    )
    return scores


def _add(panel, row):
    for name, counts in row.items():
        panel[name].update(counts)


def benchmark():
    late = defaultdict(Counter)
    for index, ((reviewed, latest), node) in enumerate(product(_flights(), _BASE)):
        # The two requests share a baseline and target. Deliver the newer
        # reply first. Count only the delayed one in the comparison.
        older, newer = f"r{2 * index:04d}", f"r{2 * index + 1:04d}"
        source, tip = _render(reviewed), _render(latest)
        first = issue_reply(_BEFORE, source, node, request=older)
        second = issue_reply(_BEFORE, tip, node, request=newer)
        fresh = verify_reply(second, node, request=newer, before=_BEFORE, reviewed=tip, latest=tip)
        facts, status = _replay(latest)
        if not fresh["current"] or second["action"] != _action(node, facts, status[node]):
            raise RuntimeError("newer reply disagrees with replay at issue")
        try:
            # Change the expected request only, even if both snapshots coincide.
            verify_reply(first, node, request=newer, before=_BEFORE, reviewed=source, latest=tip)
        except WireError:
            late["controls"]["wrong_request_rejected"] += 1
        else:
            raise RuntimeError("delayed reply accepted under a different request ID")
        late["controls"]["newer_current"] += 1
        _add(late, _measure(first, node, older, reviewed, latest))

    # Repeat the very same late reply under an outage and two possible
    # recoveries. Do not pool these attempts as independent messages.
    outage, restored, reissued = (defaultdict(Counter) for _ in range(3))
    for index, ((reviewed, missing, recovered), node) in enumerate(product(_outages(), _BASE)):
        request = f"s{index:04d}"
        reply = issue_reply(_BEFORE, _render(reviewed), node, request=request)
        _add(outage, _measure(reply, node, request, reviewed, reviewed, missing))
        _add(restored, _measure(reply, node, request, reviewed, reviewed))
        _add(reissued, _measure(reply, node, request, reviewed, recovered))
    return {"late": late, "outage": outage, "restored": restored, "reissued": reissued}


if __name__ == "__main__":
    print(canonical(benchmark()))
