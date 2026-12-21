"""Synthetic refund, release and dispatch reviews held out from route design.

A supervisor issues a hold after an approval. The last record withdraws one
of those two statements. The second desk has only observations from other
writers, so its exact history is compatible with either correction.
"""

from dataclasses import dataclass, replace
from random import Random
from string import ascii_letters, digits

from premisewire import Journal, canonical, parse


@dataclass(frozen=True, slots=True)
class Case:
    name: str
    goal: str
    opening: Journal
    end: Journal
    local: Journal | None
    alternate: Journal


@dataclass(frozen=True)
class _Review:
    goal: str
    supervisor: str
    permit: str
    block: str
    checks: tuple[tuple[str, str], ...]


_REFUND = _Review(
    "refund",
    "cashier",
    "authorized",
    "disputed",
    (("billing", "paid"), ("returns", "received")),
)
_RELEASE = _Review(
    "publish",
    "reviewer",
    "approved",
    "blocked",
    (("runner", "tests_pass"), ("scanner", "scan_pass"), ("builder", "built")),
)
_FREIGHT = _Review(
    "dispatch",
    "foreman",
    "cleared",
    "detained",
    (("scale", "weighed"), ("yard", "loaded"), ("carrier", "booked"), ("gate", "sealed")),
)


def _note(rng, style, check, seq):
    label = f"{check} #{seq}"
    if style == "note":
        return label
    if style == "repeat":
        return f"{label} " + "Confirmation attached. " * 17
    if style == "trace":
        # Opaque test and scanner payloads, generated locally without customer data.
        return f"{label} " + "".join(rng.choices(ascii_letters + digits, k=458))
    if style == "metrics":
        return f"{label} " + " ".join(str(rng.randrange(1000)) for _ in range(96))
    if style == "manifest":
        return f"📦 {label} 荷物 " + " ".join(f"箱{rng.randrange(10000)}" for _ in range(64))
    if style == "copy":
        # Independent writers cite the same sequence of attachment references.
        return "Attachment " + "".join(Random(seq).choices(ascii_letters + digits, k=384))
    raise ValueError(style)


def _groups(events, size, gap=False):
    return [
        dict(
            kind="gap" if gap and i == 0 else "commit", events=[e.id for e in events[i : i + size]]
        )
        for i in range(0, len(events), size)
    ]


def _build(name, review, rounds, batch, *streams, gap=False, deny=False):
    """Each stream describes its evidence style, new rows and locally available rows."""
    rng = Random(name)
    owner = review.supervisor
    feeds = list(zip(review.checks, streams, strict=True))
    required = " & ".join(check for _, check in review.checks)
    lines = [
        f"wire 1 {name}",
        f"source {owner} {review.permit} {review.block}",
        *(f"source {writer} {check}" for writer, check in review.checks),
        f"rule allow {review.goal} <- {review.permit} & {required}",
        f"rule halt !{review.goal} <- {review.block}",
    ]
    for seq in range(1, rounds + 1):
        for writer, check in review.checks:
            lines.append(f'{writer}:{seq} + {check} "Earlier confirmation {seq}"')
    lines.append(f'{owner}:1 + {review.permit} "Approval recorded for {name}."')
    count = rounds * len(feeds) + 1
    lines.append(f'{owner}:2 + {review.block} "Hold recorded for {name}."')
    for offset in range(1, 1 + max(n for _, (_, n, _) in feeds)):
        for (writer, check), (style, n, _) in feeds:
            if offset <= n:
                seq = rounds + offset
                note = _note(rng, style, check, seq)
                lines.append(f"{writer}:{seq} + {check} {canonical(note)}")
    lines.append(f'{owner}:3 - {owner}:2 "Hold belongs to another ticket."')
    policy, events = parse("\n".join(lines))
    other = replace(events[-1], value=f"{owner}:1", evidence="Approval belongs to another ticket.")
    cuts = _groups(events[:count], 8)
    opening = Journal(policy, name, events[:count], boundaries=cuts)
    cuts += _groups(events[count:-1], batch, gap) + _groups(events[-1:], 1)
    allowed = Journal(policy, name, events, boundaries=cuts)
    blocked = Journal(policy, name, (*events[:-1], other), boundaries=cuts)

    limits = {writer: rounds + here for (writer, _), (_, _, here) in feeds if here}
    known = [e for e in events if e.seq <= limits.get(e.agent, 0)]
    local = Journal(policy, "mirror", known, boundaries=_groups(known, 13)) if known else None
    end, alternate = (blocked, allowed) if deny else (allowed, blocked)
    return Case(name, review.goal, opening, end, local, alternate)


def cases():
    """Return each review once, independently of the link or delivery method."""
    yield _build("refund_note", _REFUND, 1, 1, ("note", 1, 1), ("note", 2, 0))
    yield _build("refund_forms", _REFUND, 9, 4, ("repeat", 12, 10), ("repeat", 12, 9), deny=True)
    yield _build("refund_scans", _REFUND, 2, 3, ("note", 1, 0), ("trace", 19, 18), gap=True)
    yield _build("refund_copy", _REFUND, 4, 2, ("copy", 16, 16), ("copy", 16, 0))
    yield _build("refund_receipt", _REFUND, 5, 1, ("note", 1, 1), ("trace", 26, 0), deny=True)
    yield _build("refund_offline", _REFUND, 2, 1, ("note", 2, 0), ("repeat", 4, 0))

    yield _build("release_patch", _RELEASE, 10, 2, ("note", 3, 2), ("note", 1, 1), ("note", 1, 0))
    yield _build(
        "release_log", _RELEASE, 170, 8, ("trace", 35, 30), ("metrics", 9, 7), ("note", 2, 0)
    )
    yield _build(
        "release_repeat",
        _RELEASE,
        1,
        5,
        ("repeat", 25, 25),
        ("repeat", 18, 18),
        ("repeat", 12, 12),
        gap=True,
    )
    yield _build(
        "release_sample",
        _RELEASE,
        30,
        1,
        ("trace", 12, 2),
        ("note", 2, 0),
        ("metrics", 8, 0),
        deny=True,
    )
    yield _build(
        "release_scan",
        _RELEASE,
        3,
        11,
        ("trace", 3, 0),
        ("trace", 24, 24),
        ("repeat", 7, 3),
        deny=True,
    )
    yield _build(
        "release_offline",
        _RELEASE,
        80,
        7,
        ("trace", 15, 0),
        ("metrics", 8, 0),
        ("note", 1, 0),
        gap=True,
    )

    yield _build(
        "freight_gate",
        _FREIGHT,
        1,
        1,
        ("note", 1, 1),
        ("note", 1, 1),
        ("note", 1, 1),
        ("note", 1, 1),
        deny=True,
    )
    yield _build(
        "freight_manifest",
        _FREIGHT,
        6,
        4,
        ("metrics", 8, 4),
        ("manifest", 16, 14),
        ("note", 1, 0),
        ("trace", 8, 7),
    )
    yield _build(
        "freight_seal",
        _FREIGHT,
        25,
        8,
        ("note", 4, 0),
        ("manifest", 8, 0),
        ("repeat", 3, 0),
        ("trace", 6, 6),
        gap=True,
        deny=True,
    )
    yield _build(
        "freight_scale",
        _FREIGHT,
        125,
        6,
        ("metrics", 37, 37),
        ("note", 4, 4),
        ("note", 2, 0),
        ("repeat", 3, 0),
    )
    yield _build(
        "freight_label",
        _FREIGHT,
        2,
        3,
        ("metrics", 6, 0),
        ("manifest", 5, 1),
        ("repeat", 1, 1),
        ("trace", 4, 0),
        deny=True,
    )
    yield _build(
        "freight_shared",
        _FREIGHT,
        3,
        5,
        ("copy", 14, 14),
        ("copy", 14, 0),
        ("copy", 14, 14),
        ("copy", 14, 0),
    )
