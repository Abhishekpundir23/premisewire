"""Independent release tests, a shared approval and a deliberately deep stress case."""

from premisewire import parse

from .reference import Reference

WIDTH = 16


def chain(depth=120, cycles=64):
    """A stress test for policies where one change forces every rule to run."""
    lines = ["wire 1 ladder", "source ci approved blocked passed0"]
    parent = "approved"
    for i in range(depth):
        lines.append(f"rule relay{i} link{i} <- {parent}")
        parent = f"link{i}"
    lines.extend(
        [
            f"rule release ship0 <- {parent} & passed0",
            "rule stop !ship0 <- blocked",
            'ci:1 + passed0 "test"',
            'ci:2 + approved "approved"',
        ]
    )
    for i in range(3, 3 + 2 * cycles, 2):
        lines.append(f'ci:{i} - ci:{i - 1} "hold"')
        lines.append(f'ci:{i + 1} + approved "release"')
    policy, events = parse("\n".join(lines))
    groups = (events[:2],) + tuple((event,) for event in events[2:])
    return Reference(policy, events, ("ship0",)), groups


def releases():
    goals = tuple(f"ship{i}" for i in range(WIDTH))
    tests = tuple(f"passed{i}" for i in range(WIDTH))
    lines = ["wire 1 rollout", "source ci approved blocked note " + " ".join(tests)]
    for i, goal in enumerate(goals):
        lines.append(f"rule release{i} {goal} <- approved & {tests[i]}")
        lines.append(f"rule stop{i} !{goal} <- blocked")
    for i, atom in enumerate(("approved", *tests), 1):
        lines.append(f'ci:{i} + {atom} "initial check"')

    def build(name, updates, *, split=False, padding=0, selected=goals):
        script = lines.copy()
        seq = WIDTH + 1
        for _ in range(padding):
            script.append(f'ci:{seq + 1} + blocked "temporary hold"')
            script.append(f'ci:{seq + 2} - ci:{seq + 1} "released"')
            seq += 2
        for i, update in enumerate(updates, seq + 1):
            script.append(f'ci:{i} {update} "recheck"')
        policy, events = parse("\n".join(script))
        groups = (events[:seq],)
        if split:
            groups += tuple((e,) for e in events[seq:])
        else:
            groups += (events[seq:],)
        return name, Reference(policy, events, selected), groups

    yield build("single", ["- ci:2"], selected=goals[:1])
    yield build("sparse", ["- ci:2"])
    yield build("shared", ["- ci:1"])
    yield build("replace", ["- ci:2", "+ passed0"])
    yield build("unrelated", ["+ note"])
    hold = ["+ blocked", f"- ci:{WIDTH + 2}"]
    yield build("separate", hold, split=True)
    yield build("together", hold)
    yield build("long", ["- ci:2"], padding=(2048 - WIDTH - 2) // 2)
    yield "chain", *chain()
