"""Two reviewers of build 42 and a direct application check for their release policy."""

from dataclasses import dataclass
from itertools import zip_longest

from premisewire import Journal, Policy, parse

_POLICY = """wire 1 checkout
source reviewer approved
source runner tests.pass tests.failed
source board waiver signed
source security hold
source monitor heartbeat
rule checks verified <- approved & tests.pass
rule allow release.ready <- verified
rule exception release.ready <- waiver & signed
rule stop !release.ready <- tests.failed
rule freeze !release.ready <- hold
"""


@dataclass(frozen=True, slots=True)
class Case:
    name: str
    policy: Policy
    goal: str
    left: Journal
    right: Journal
    expected: dict
    left_source: str
    right_source: str


def _decision(active):
    """Only the release desk's rules. Conflicting inputs satisfy neither sign."""
    facts = {value for value, _ in active.values()}
    positive = {f for f in facts if not f.startswith("!") and "!" + f not in facts}
    allow = {"approved", "tests.pass"} <= positive or {"waiver", "signed"} <= positive
    stop = bool({"tests.failed", "hold"} & positive)
    if allow:
        return "conflict" if stop else "supported"
    return "refuted" if stop else "unknown"


def _history(desk):
    """Rebuild full active sets at every save, even when nothing changed."""
    events = {e.id: e for e in desk.events}
    assertions = {}
    retired = {}
    evidence, verdict = [], []
    old = {}
    before = _decision(old)
    for at, group in enumerate(desk.boundaries, 1):
        for key in group["events"]:
            event = events[key]
            if event.kind == "retract":
                retired[event.value] = key
            elif event.value.removeprefix("!") != "heartbeat":
                # Include the waiver path even when it lacks a signature.
                assertions[key] = (event.value, event.evidence)
        active = {k: v for k, v in assertions.items() if k not in retired}
        after = _decision(active)
        change = dict(
            at=at,
            kind=group["kind"],
            before=before,
            after=after,
            added=sorted(active.keys() - old.keys()),
            withdrawn=[dict(id=k, by=retired[k]) for k in sorted(old.keys() - active.keys())],
        )
        if active != old:
            evidence.append((active, change))
        if before != after:
            verdict.append((after, change))
        before, old = after, active
    return (old, evidence), (before, verdict)


def _compare(left, right, gap):
    # Compare saved states, ignoring repeats and the particular save numbers.
    (a, changes), (b, other) = left, right
    first = None
    for i, (x, y) in enumerate(zip_longest(changes, other), 1):
        if x is None or y is None or x[0] != y[0]:
            first = dict(index=i, left=x and x[1], right=y and y[1])
            break
    if gap and a == b:
        result = "uncertain"
    else:
        result = "same" if first is None else "different"
    return dict(result=result, first=first)


def _records(left, right):
    # Tabulate the full writer streams, including the previous-record field.
    a = {(e.agent, e.seq): e for e in left.events}
    b = {(e.agent, e.seq): e for e in right.events}
    counts = {name: dict(count=0, first=None) for name in ("left_only", "right_only", "forks")}
    for key in sorted(a.keys() | b.keys()):
        if key not in b:
            kind = "left_only"
        elif key not in a:
            kind = "right_only"
        elif a[key] != b[key]:
            kind = "forks"
        else:
            continue
        row = counts[kind]
        if not row["count"]:
            row["first"] = f"{key[0]}:{key[1]}"
        row["count"] += 1
    return counts


def baseline(left, right):
    """Compare two trusted build histories without using the general evaluator."""
    publication = None
    for at, (x, y) in enumerate(zip_longest(left.boundaries, right.boundaries), 1):
        if x != y:
            publication = dict(at=at, left=x, right=y)
            break
    gap = any(g["kind"] == "gap" for d in (left, right) for g in d.boundaries)
    left_facts, left_answers = _history(left)
    right_facts, right_answers = _history(right)
    return dict(
        records=_records(left, right),
        publication=publication,
        evidence=_compare(left_facts, right_facts, gap),
        verdict=_compare(left_answers, right_answers, gap),
    )


def _save(*records, gap=False):
    return ("gap" if gap else "commit", records)


def _pairs():
    approve = 'reviewer:1 + approved "Approved checkout build 42."'
    passed = 'runner:1 + tests.pass "All checkout tests passed."'
    dispute = 'runner:2 + !tests.pass "Rerun disputes the earlier pass."'
    fail = 'runner:3 + tests.failed "Rerun failed on mobile."'
    correct = 'runner:4 - runner:2 "The mobile rerun tested build 41."'
    clear = 'runner:5 - runner:3 "The failure belongs to build 41."'
    retire = 'reviewer:2 - reviewer:1 "Retire the first sign-off."'
    new = 'reviewer:3 + approved "Second reviewer confirmed build 42."'
    start = _save(approve, passed)
    failure = _save(dispute, fail)
    recovery = _save(correct, clear)
    cancel = _save(dispute, fail, correct, clear)
    gap = _save(dispute, fail, correct, clear, gap=True)
    renew = _save(retire, new)
    hold = _save('security:1 + hold "Investigating the package signature."')
    waiver = _save('board:1 + waiver "Exception requested for this build."')
    signature = _save('board:2 + signed "The review board signed the exception."')
    pulses = [f'monitor:{i} + heartbeat "Health check {i}."' for i in range(1, 13)]
    pulse = _save(pulses[0])
    visible = (start, failure, recovery)
    atomic = (start, cancel)

    # The same records can produce different visible decisions.
    yield "visible_recovery", visible, atomic
    yield "recovery_swapped", atomic, visible
    yield "gap_vs_recovery", (start, gap), visible
    yield "gap_vs_atomic", (start, gap), atomic
    yield "gap_on_both", (start, gap), (start, gap)
    yield "gap_closing_failure", (start, _save(dispute, fail, gap=True)), (start,)
    yield "gap_closing_approval", (start, _save(retire, new, gap=True)), (start,)
    yield "unrelated_gap", (start, _save(pulses[0], gap=True)), (start, pulse)

    # Distinguish a changed decision from a change to its supporting facts.
    yield "approval_split", (start, _save(retire), _save(new)), (start, renew)
    yield "approval_replaced", (start, renew), (start,)
    yield "order_swapped", (_save(approve), _save(passed)), (_save(passed), _save(approve))
    yield "opening_grouped", (start,), (_save(approve), _save(passed))
    yield "inactive_path", (start, waiver), (start,)
    yield (
        "waiver_timing",
        (start, waiver, signature, failure, recovery),
        (start, failure, waiver, signature, recovery),
    )

    # Different prefixes and combinations of writer streams.
    yield "missing_correction", visible, (start, failure)
    yield "missing_correction_swapped", (start, failure), visible
    yield "both_missing", (start, hold), (start, failure)
    yield "missing_approval", (start,), (_save(passed),)
    yield "missing_cancelled", atomic, (start,)
    yield "partial_correction", (start, failure, _save(correct)), visible

    # Same writer and sequence with changed proof, claim or withdrawal.
    alternate = _save(approve, 'runner:1 + tests.pass "Checkout passed in Montréal."')
    yield "forked_proof", (start,), (alternate,)
    failed = _save(approve, 'runner:1 + tests.failed "Checkout failed."')
    yield "forked_verdict", (start,), (failed,)
    other = _save('runner:4 - runner:2 "Dispute withdrawn by the team."', clear)
    yield "forked_withdrawal", visible, (start, failure, other)
    yield "forked_chain", visible, (alternate, failure, recovery)
    extra = _save(
        'reviewer:2 + approved "Duplicate approval."',
        'reviewer:3 - reviewer:2 "Cancel the duplicate."',
        'reviewer:4 - reviewer:1 "Retire the first sign-off."',
    )
    yield "withdrawal_id", (start, _save(retire)), (start, extra)
    first = _save('reviewer:1 + approved "Approved on the second device."', passed)
    yield "gap_with_retired_fork", (start, _save(retire, new, gap=True)), (first, renew)
    other_pulse = _save('monitor:1 + heartbeat "Backup monitor online."')
    yield "unrelated_fork", (start, pulse), (start, other_pulse)

    # Heartbeats do not count as decision changes. They can shift a local save number.
    yield "identical", visible, visible
    yield "delayed_heartbeat", (start, pulse, failure, recovery), (start, failure, pulse, recovery)
    yield "noise_only", (start, pulse), (start,)
    yield (
        "delayed_failure",
        (start, renew, pulse, failure, hold),
        (start, pulse, renew, _save(pulses[1]), hold, failure),
    )
    yield "numeric_tail", (start, _save(*pulses)), (start, pulse)


def _desk(receiver, saves):
    groups = []
    lines = []
    for kind, records in saves:
        groups.append(dict(kind=kind, events=[r.split()[0] for r in records]))
        lines.extend(records)
    source = _POLICY + "\n".join(lines) + "\n"
    policy, events = parse(source)
    return policy, Journal(policy, receiver, events, boundaries=groups), source


def cases():
    """Yield ordered pairs. All comparisons start before either desk has saved a claim."""
    for name, qa, release in _pairs():
        policy, left, left_source = _desk("qa", qa)
        _, right, right_source = _desk("release", release)
        yield Case(
            name,
            policy,
            "release.ready",
            left,
            right,
            baseline(left, right),
            left_source,
            right_source,
        )
