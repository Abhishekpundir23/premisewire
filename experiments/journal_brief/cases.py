"""Four release desks with six histories each and a direct application baseline.

The same observations can span two commits, one commit or a gap. In all
three cases the final pass cites the original approval and check.
"""

from dataclasses import dataclass

from premisewire import Journal, Policy, parse


@dataclass(frozen=True, slots=True)
class Case:
    name: str
    source: str
    policy: Policy
    opening: Journal
    end: Journal
    goal: str
    expected: dict


# Check writer, decision, check label, unrelated saves before the review.
_DESKS = {
    "checkout": ("runner", "release.ready", "Checkout tests", 1),
    "scan": ("scanner", "publish.ready", "Dependency scan", 0),
    "package": ("builder", "package.ready", "Package build", 2),
    "migration": ("validator", "deploy.ready", "Migration rehearsal", 3),
}


def template(opening: Journal, end: Journal) -> dict:
    """Read trusted fixture records with the release application's own two rules.

    The host supplies the correct histories. There is no packet or approval
    check here. The template only knows these desks and their starting state.
    """
    check = opening.receiver
    passed, failed = f"{check}.pass", f"{check}.failed"
    watched = {"approved", passed, "!" + passed, failed}

    def decision(active):
        facts = set(active.values())
        ready = {"approved", passed} <= facts and "!" + passed not in facts
        blocked = failed in facts
        if ready == blocked:
            raise ValueError("expected exactly one release decision at a saved endpoint")
        return "supported" if ready else "refuted"

    # The opening contains two positive assertions. Keep event identifiers
    # so replacing an approval remains visible even when its value is unchanged.
    active = {e.id: e.value for e in opening.events}
    before = status = decision(active)
    events = {e.id: e for e in end.events}
    groups = end.boundaries[len(opening.boundaries) :]
    changes = []
    verdicts = []
    gaps = []
    for at, group in enumerate(groups, 1):
        if group["kind"] == "gap":
            gaps.append(at)
        old = active.copy()
        withdrawals = {}
        for key in group["events"]:
            event = events[key]
            if event.kind == "assert" and event.value in watched:
                active[key] = event.value
            elif event.kind == "retract" and event.value in active:
                del active[event.value]
                withdrawals[event.value] = key
        if old == active:
            continue
        after = decision(active)
        if status != after:
            verdicts.append(at)
        changes.append(
            dict(
                at=at,
                kind=group["kind"],
                change="verdict" if status != after else "evidence",
                before=status,
                after=after,
                added=sorted(active.keys() - old.keys()),
                withdrawn=[
                    dict(id=key, by=withdrawals[key]) for key in sorted(old.keys() - active.keys())
                ],
            )
        )
        status = after

    first = changes[0]["at"] if changes else None
    first_verdict = verdicts[0] if verdicts else None
    last_verdict = verdicts[-1] if verdicts else None
    if before != status:
        outcome = "changed"
    elif verdicts:
        outcome = "returned"
    elif gaps:
        outcome = "uncertain"
    else:
        outcome = "evidence" if changes else "steady"
    return dict(
        before=before,
        after=status,
        outcome=outcome,
        steps=len(groups),
        gaps=gaps,
        first=first,
        first_verdict=first_verdict,
        last_verdict=last_verdict,
        changes=[c for c in changes if c["at"] in (first, first_verdict, last_verdict)],
    )


def _build(desk, scenario):
    writer, goal, label, delay = _DESKS[desk]
    lines = [
        f"wire 1 {desk}",
        f"source {writer} {desk}.pass {desk}.failed",
        "source approval approved",
        "source alerts heartbeat",
        f"rule allow {goal} <- approved & {desk}.pass",
        f"rule stop !{goal} <- {desk}.failed",
    ]
    cuts = []

    def save(*records, kind="commit"):
        lines.extend(records)
        cuts.append(dict(kind=kind, events=[row.split()[0] for row in records]))

    save('approval:1 + approved "Reviewer approved build 17."')
    save(f'{writer}:1 + {desk}.pass "{label} passed for build 17."')
    for i in range(delay):
        save(
            f'alerts:{2 * i + 1} + heartbeat "Worker online."',
            f'alerts:{2 * i + 2} + heartbeat "Queue online."',
        )
    if scenario in ("evidence", "replaced_returned"):
        save(
            'approval:2 - approval:1 "Retire the original review."',
            'approval:3 + approved "Second reviewer confirmed build 17."',
        )
    if scenario != "evidence":
        # The failed rerun disputes the earlier pass and blocks release.
        # Correction of the run assignment restores the original evidence.
        failure = [
            f'alerts:{2 * delay + 1} + heartbeat "Log collector online."',
            f'{writer}:2 + !{desk}.pass "{label} rerun disputes the pass."',
            f'{writer}:3 + {desk}.failed "{label} failed on the rerun."',
        ]
        recovery = [
            f'{writer}:4 - {writer}:2 "The rerun tested build 16."',
            f'{writer}:5 - {writer}:3 "Remove the failure from build 17."',
        ]
        if scenario in ("steady", "gap"):
            save(*failure, *recovery, kind="gap" if scenario == "gap" else "commit")
        else:
            save(*failure)
            if scenario != "failed":
                save(*recovery)
        save(f'alerts:{2 * delay + 2} - alerts:{2 * delay + 1} "Log collector offline."')

    source = "\n".join(lines) + "\n"
    policy, events = parse(source)
    opening = Journal(policy, desk, events[:2], boundaries=cuts[:2])
    end = Journal(policy, desk, events, boundaries=cuts)
    return Case(f"{desk}_{scenario}", source, policy, opening, end, goal, template(opening, end))


def cases():
    """Yield the same six reviews at each desk, varying the position of the first change."""
    for desk in _DESKS:
        for scenario in ("steady", "returned", "evidence", "gap", "failed", "replaced_returned"):
            yield _build(desk, scenario)
