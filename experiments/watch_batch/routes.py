"""New deterministic dispatch schedules. Every route has its own line of relays."""

from collections import Counter
from dataclasses import dataclass

from premisewire import Journal, Policy, parse


@dataclass(frozen=True)
class Schedule:
    name: str
    routes: int
    rules_per_route: int
    publications: int
    action: str


# Fixed before the measurements. Vary both sides of each planning threshold.
SCHEDULES = (
    Schedule("one", 4, 2, 1, "gate"),
    Schedule("seven", 4, 2, 7, "gate"),
    Schedule("eight", 4, 2, 8, "gate"),
    Schedule("narrow", 1, 7, 96, "gate"),
    Schedule("local15", 4, 8, 15, "local"),
    Schedule("local16", 4, 8, 16, "local"),
    Schedule("selective", 8, 4, 64, "local"),
    Schedule("shared", 8, 8, 32, "gate"),
    Schedule("inactive", 8, 8, 32, "inactive"),
    Schedule("replacement", 8, 8, 32, "replace"),
    Schedule("opposed", 8, 8, 32, "blocked"),
    Schedule("disputed", 8, 8, 32, "dispute"),
    Schedule("combined", 4, 8, 16, "paired"),
    Schedule("gaps", 4, 8, 16, "gap"),
    Schedule("unwatched", 4, 8, 64, "external"),
    Schedule("mixed", 6, 10, 64, "mixed"),
    Schedule("deep", 1, 96, 48, "dispute"),
    Schedule("long", 3, 16, 256, "mixed"),
)


@dataclass(frozen=True)
class Delivery:
    policy: Policy
    goals: tuple[str, ...]
    opening: Journal
    closing: Journal
    later: Journal


def _policy(spec):
    lines = [
        "wire 1 dispatch",
        "source gate permit",
        "source audit permit blocked",
        "source safety unsafe blocked",
        "source depot " + " ".join(f"clear{i}" for i in range(spec.routes + 1)),
    ]
    for i in range(spec.routes):
        body = f"permit & clear{i} & !unsafe"
        # All but two rules relay the condition before its final signed decision.
        for j in range(spec.rules_per_route - 2):
            lines.append(f"rule relay{i}_{j} stage{i}.{j} <- {body}")
            body = f"stage{i}.{j}"
        lines.append(f"rule dispatch{i} send{i} <- {body}")
        lines.append(f"rule stop{i} !send{i} <- blocked")
    lines.append(f"rule reserve backorder <- clear{spec.routes} & permit")
    return lines


def build(spec):
    source = _policy(spec)
    active = {}
    seq = Counter()
    groups = []
    sizes = []

    def toggle(writer, literal):
        seq[writer] += 1
        key = f"{writer}:{seq[writer]}"
        previous = active.pop((writer, literal), None)
        if previous:
            source.append(f'{key} - {previous} "Withdraw report"')
        else:
            source.append(f'{key} + {literal} "Issue report"')
            active[writer, literal] = key
        return key

    def save(*changes, gap=False):
        keys = [toggle(writer, literal) for writer, literal in changes]
        groups.append(dict(kind="gap" if gap else "commit", events=keys))
        sizes.append(sum(seq.values()))

    gate = ("gate", "permit")
    blocker = ("audit", "blocked")
    dispute = ("audit", "!permit")
    lanes = [("depot", f"clear{i}") for i in range(spec.routes + 1)]
    initial = [gate, *lanes]
    if spec.action != "inactive":
        initial.append(("safety", "!unsafe"))
    save(*initial)

    for i in range(spec.publications):
        local = lanes[(i // 2) % spec.routes]
        action = spec.action
        if action == "mixed":
            # Three writers, including a lane outside the watch. Mark groups
            # containing a blocker as having unknown internal boundaries.
            action = ("gate", "external", "dispute", "blocked")[i // 2 % 4]
            update = {"gate": gate, "external": lanes[-1], "dispute": dispute, "blocked": blocker}
            save(update[action], local, gap=action == "blocked")
        elif action in ("paired", "gap"):
            save(blocker, blocker, gap=action == "gap")
        elif action == "replace":
            save(gate, gate)
        else:
            update = {
                "gate": gate,
                "inactive": gate,
                "external": lanes[-1],
                "local": local,
                "blocked": blocker,
                "dispute": dispute,
            }
            save(update[action])

    # A third party raises and then withdraws a safety warning after delivery.
    # The caller will resume each retained result using incremental evaluation.
    for _ in range(2):
        save(("safety", "unsafe"), ("safety", "blocked"))
    policy, events = parse("\n".join(source))

    def journal(stop):
        return Journal(policy, "operations", events[: sizes[stop - 1]], boundaries=groups[:stop])

    goals = tuple(f"send{i}" for i in range(spec.routes))
    return Delivery(policy, goals, journal(1), journal(len(groups) - 2), journal(len(groups)))
