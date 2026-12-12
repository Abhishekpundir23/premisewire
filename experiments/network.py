"""Offline corrections across a five-agent release workflow."""

from collections import Counter
from itertools import product

from premisewire import canonical, trace_network

# An integer withdraws a preceding assertion by its one-based event number.
_BUILD = {
    "replay": (),
    "note": ("note",),
    "resolved": ("!built", 2),
    "reissued": (1, "built"),
    "withdrawn": (1,),
    "failure": (1, "!built"),
    "disputed": ("!built",),
}
_LAB = (((), ()), ((), ("tested",)), (("tested",), ()), (("tested",), (1,)))
_SIGN = ((), (1,), (1, "!signed"))
_DOCS = ((), (1,))
_OUTAGES = (("build",), ("qa",), ("release",), ("qa", "release"))

_BLOCKS = {
    "build": """node build built
wire 1 build.one
source writer built note""",
    "qa": """node qa ready
use build as built
wire 1 qa.one
source writer tested
rule primary ready <- built
rule backup ready <- tested
rule reject !ready <- !built""",
    "release": """node release ready
use build as built
wire 1 release.one
source writer signed
rule accept ready <- built & signed
rule broken !ready <- !built
rule unsigned !ready <- !signed""",
    "coord": """node coord ready
use qa as checked
use release as packaged
wire 1 coord.one
rule accept ready <- checked & packaged
rule test_failure !ready <- !checked
rule package_failure !ready <- !packaged""",
    "docs": """node docs published
wire 1 docs.one
source writer published""",
}

# The answer key uses complete sets of ancestors and direct truth tables.
_SCOPE = {
    "build": {"build"},
    "qa": {"build", "qa"},
    "release": {"build", "release"},
    "coord": {"build", "qa", "release", "coord"},
    "docs": {"docs"},
}
# Ordinary work queue for the two dependency-aware baselines.
_NEXT = {"build": {"qa", "release"}, "qa": {"coord"}, "release": {"coord"}}


def _cases(missing):
    for build, (lab, update), sign, docs in product(_BUILD.values(), _LAB, _SIGN, _DOCS):
        before = {
            "build": ("built",),
            "qa": lab,
            "release": ("signed",),
            "docs": ("published",),
            "coord": (),
        }
        extra = {"build": build, "qa": update, "release": sign, "docs": docs, "coord": ()}
        if any(extra[node] for node in missing):
            continue  # Retain only the last observed history at an unavailable source.
        yield before, {node: before[node] + extra[node] for node in before}


def _render(logs):
    rows = ["network 1 release.study"]
    for node, block in _BLOCKS.items():
        rows.append(block)
        for i, event in enumerate(logs[node], 1):
            value = f"- writer:{event}" if isinstance(event, int) else f"+ {event}"
            rows.append(f'writer:{i} {value} "{node} report {i}"')
    return "\n".join(rows) + "\n"


def _status(positive, negative):
    if positive:
        return "conflict" if negative else "supported"
    return "refuted" if negative else "unknown"


def _replay(logs):
    """Reconstruct active observations and all verdicts without the interpreter."""
    facts = {}
    for node, history in logs.items():
        live = {}
        for i, event in enumerate(history, 1):
            if isinstance(event, int):
                del live[event]
            elif event != "note":
                live[i] = event
        facts[node] = live

    build = facts["build"].values()
    built = _status("built" in build, "!built" in build)
    qa = _status(built == "supported" or bool(facts["qa"]), built == "refuted")
    signing = facts["release"].values()
    release = _status(
        built == "supported" and "signed" in signing, built == "refuted" or "!signed" in signing
    )
    coord = _status(qa == release == "supported", "refuted" in (qa, release))
    return facts, {
        "build": built,
        "qa": qa,
        "release": release,
        "coord": coord,
        "docs": _status(bool(facts["docs"]), False),
    }


def _active_ids(history):
    # IDs suffice for these append-only logs with immutable prefixes.
    withdrawn = {ev for ev in history if isinstance(ev, int)}
    return {
        i
        for i, ev in enumerate(history, 1)
        if isinstance(ev, str) and ev != "note" and i not in withdrawn
    }


def _queue(edited):
    pending, visited = list(edited), set()
    while pending:
        node = pending.pop()
        if node not in visited:
            pending.extend(_NEXT.get(node, ()))
            visited.add(node)
    return visited


def _score(flagged, stale, blocked):
    return Counter(
        reviews=len(flagged),
        missed_stale=len(stale - flagged),
        missed_blocked=len(blocked - flagged),
        excess=len(flagged - stale - blocked),
    )


def _measure(before, after, missing):
    old, initial = _replay(before)
    new, final = _replay(after)
    offline = set(missing)
    edited = {node for node in old if old[node] != new[node]}
    report = trace_network(_render(before), _render(after), unavailable=missing)
    groups = {state: set() for state in ("blocked", "changed", "renew", "current")}
    for node, scope in _SCOPE.items():
        absent = scope & offline
        origins = scope & (offline | edited)
        if absent:
            state = "blocked"
            final[node] = None
        elif initial[node] != final[node]:
            state = "changed"
        else:
            state = "renew" if origins else "current"
        groups[state].add(node)
        row = report["nodes"][node]
        start, end = (report[key]["nodes"][node] for key in ("before", "after"))
        parents = {name for name, children in _NEXT.items() if node in children}
        via = sorted(p for p in parents if _SCOPE[p] & origins)
        if not (
            start["status"] == initial[node]
            and end["status"] == final[node]
            and (start["receipt"] == end["receipt"]) == (state == "current")
            and row["state"] == state
            and row["origins"] == sorted(origins)
            and row["via"] == via
            and row["missing"] == sorted(absent)
            and row["local_changed"] is (None if node in offline else node in edited)
        ):
            raise RuntimeError(f"unexpected trace at {node} for {before}, {after}, {missing}")
    if any(report[key] != sorted(nodes) for key, nodes in groups.items()):
        raise RuntimeError("trace summary disagrees with full replay")

    stale = groups["changed"] | groups["renew"]
    blocked = groups["blocked"]
    active = {n for n in before if _active_ids(before[n]) != _active_ids(after[n])}
    readers = {
        "review_all": set(before),
        "verdict_only": {n for n in before if initial[n] != final[n]},
        "any_event": _queue(offline | {n for n in before if before[n] != after[n]}),
        "active_ids": _queue(offline | active),
        "premisewire": set(report["review"]),
    }
    if report["review"] != sorted(stale | blocked) or readers["active_ids"] != stale | blocked:
        raise RuntimeError("dependency review disagrees with full replay")
    return {
        "outcomes": Counter({key: len(nodes) for key, nodes in groups.items()}),
        "cases": Counter(
            pairs=1,
            decisions=len(before),
            affected=bool(stale | blocked),
            coordinator_renew="coord" in groups["renew"],
            unchanged_support=sum(final[n] == "supported" for n in groups["renew"]),
            disputed=sum(status == "conflict" for status in final.values()),
            unknown=sum(status == "unknown" for status in final.values()),
        ),
        **{key: _score(nodes, stale, blocked) for key, nodes in readers.items()},
    }


def _panel(outages):
    totals = {}
    for missing in outages:
        for before, after in _cases(missing):
            for name, scores in _measure(before, after, missing).items():
                totals.setdefault(name, Counter()).update(scores)
    return totals


def benchmark():
    return {"available": _panel([()]), "outages": _panel(_OUTAGES)}


if __name__ == "__main__":
    print(canonical(benchmark()))
