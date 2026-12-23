"""Explain a build evidence dispute or identify one useful archival observation."""

from itertools import combinations, groupby, pairwise

from .build_review import _authorized, _evidence, _exact, _orders
from .model import WireError
from .protocol import _hash, canonical

MAX_BUILD_EXPLANATION = 1 << 20


def _relation(desk, i, j):
    x, y = desk.first[i], desk.first[j]
    if x != y:
        return "before" if x < y else "after"
    return "together" if desk.pin["mode"] == "commits" else None


def _reason(a, b):
    def witness(kind, *jobs):
        return dict(
            kind=kind,
            jobs=list(jobs),
            left=[a.first.get(i) for i in jobs],
            right=[b.first.get(i) for i in jobs],
        )

    missing = a.first.keys() ^ b.first.keys()
    if missing:
        return witness("missing", min(missing))
    for i, j in combinations(sorted(a.first), 2):
        left, right = _relation(a, i, j), _relation(b, i, j)
        if left and right and left != right:
            return witness("tie" if "together" in (left, right) else "order", i, j)
    raise WireError("inconsistent evidence disagreement")


def _counts(total, width):
    # Identify the two jobs as one to count ties. Exchanging their labels
    # pairs each remaining order with an order going the other way.
    together = total // _orders(width) * _orders(width - 1)
    separate = (total - together) // 2
    return dict(before=separate, together=together, after=separate)


def _outcomes(exact, desks, question):
    side = question["side"]
    i, j = question["jobs"]
    source = desks[side]
    other = desks["right" if side == "left" else "left"]
    batch = [k for k, t in source.first.items() if t == source.first[i]]
    counts = _counts(exact[side], len(batch))
    relation = _relation(other, i, j)
    if relation:
        shared = {answer: exact["shared"] if answer == relation else 0 for answer in counts}
    else:
        # Only jobs indistinguishable to both histories can move freely
        # within a matching schedule.
        width = sum(other.first[k] == other.first[i] for k in batch)
        shared = _counts(exact["shared"], width)

    result = {}
    for answer, count in counts.items():
        left = count if side == "left" else exact["left"]
        right = count if side == "right" else exact["right"]
        result[answer] = dict(
            left=left,
            right=right,
            shared=shared[answer],
            evidence=_evidence(left, right, shared[answer]),
        )
    return result


def _question(a, b, order):
    # A common order exists. Ties at either desk therefore form contiguous
    # runs, so any freedom to change an order appears between neighbors.
    fallback = None
    for i, j in pairwise(order):
        free_left = _relation(a, i, j) is None
        free_right = _relation(b, i, j) is None
        if not (free_left or free_right):
            continue
        t = (a if free_left else b).first[i]
        candidate = dict(side="left" if free_left else "right", jobs=[i, j], interval=[t - 1, t])
        if free_left != free_right:
            return candidate
        if fallback is None:
            fallback = candidate
    if fallback is None:
        raise WireError("inconsistent evidence uncertainty")
    return fallback


def _alternative(matching, i, j):
    # Change only the questioned desk within one of its snapshot intervals.
    # The other desk can retain the entire matching sequence.
    groups = [group.copy() for group in matching]
    index = next(k for k, group in enumerate(groups) if i in group)
    block = groups[index]
    if j in block:
        cut = block.index(j)
        groups[index : index + 1] = [block[:cut], block[cut:]]
    else:
        groups[index : index + 2] = [sorted(block + groups[index + 1])]
    return groups


def explain_build(left: list[dict], right: list[dict], *, expected: dict) -> dict:
    """Give a concrete reason or one lookup with conditional, unobserved outcomes."""
    return _explain(*_authorized(left, right, expected))


def _explain(context, a, b):
    exact = _exact(a, b)
    result = dict(
        format="premisewire/build-explanation/1",
        context=_hash(context),
        exact=exact,
        reason=None,
        question=None,
        examples=None,
        outcomes=None,
    )
    if exact["evidence"] == "different":
        result["reason"] = _reason(a, b)
    elif exact["evidence"] == "uncertain":

        def ranks(i):
            return a.first[i], b.first[i]

        # No inversion or fixed tie conflict. Joining the two observed
        # partitions gives an explicit sequence compatible with both.
        order = sorted(a.first, key=lambda i: (*ranks(i), i))
        matching = [list(block) for _, block in groupby(order, ranks)]
        question = _question(a, b, order)
        result.update(
            question=question,
            examples=dict(matching=matching, alternative=_alternative(matching, *question["jobs"])),
            outcomes=_outcomes(exact, dict(left=a, right=b), question),
        )
    return result


def verify_build_explanation(
    data: bytes, left: list[dict], right: list[dict], *, expected: dict
) -> dict:
    """Check the entire packet against a local recomputation, including examples."""
    result, _, _ = _verified_views(data, left, right, expected)
    return result


def _verified_views(data, left, right, expected):
    """Return the exact authorized histories used to recompute the explanation."""
    if type(data) is not bytes or len(data) > MAX_BUILD_EXPLANATION:
        raise WireError("expected a build explanation packet of at most 1 MiB")
    context, a, b = _authorized(left, right, expected)
    result = _explain(context, a, b)
    if canonical(result).encode() != data:
        raise WireError("build explanation differs from the checked capture histories")
    return result, a, b


def _reason_text(reason):
    i = reason["jobs"][0]
    if reason["kind"] == "missing":
        side = "left" if reason["left"][0] is not None else "right"
        t = reason[side][0]
        return [f"Only the {side} desk saw a decisive result for job {i}, first at capture {t}."]
    j = reason["jobs"][1]
    lines = []
    for side in ("left", "right"):
        x, y = reason[side]
        if x == y:
            detail = f"jobs {i} and {j} were saved together at capture {x}."
        else:
            first, last = (i, j) if x < y else (j, i)
            detail = f"job {first} appeared at capture {min(x, y)} before job {last} at capture {max(x, y)}."
        lines.append(f"On the {side}, {detail}")
    return lines


def _steps(groups):
    return " then ".join("[" + ", ".join(map(str, group)) + "]" for group in groups)


def render_build_explanation(
    data: bytes, left: list[dict], right: list[dict], *, expected: dict
) -> str:
    """Explain only a verified packet. Keep untrusted names and paths out of terminal output."""
    report = verify_build_explanation(data, left, right, expected=expected)
    exact = report["exact"]
    lines = ["Selected checks for one build attempt"]
    for key in ("verdict", "evidence"):
        label = "the same" if exact[key] == "same" else exact[key]
        lines.append(f"{key.title()} history is {label}.")
    if reason := report["reason"]:
        lines.extend(_reason_text(reason))
    if question := report["question"]:
        side = question["side"]
        i, j = question["jobs"]
        start, end = question["interval"]
        examples = report["examples"]
        lines.extend(
            [
                f"Check the {side} desk's original saves after capture {start} through capture {end}.",
                f"Was job {i} saved before job {j}, together with it, or after it?",
                "These examples are hypothetical. Each bracket represents one save.",
                f"Both desks could have saved {_steps(examples['matching'])}.",
                f"The {side} desk alone could instead have saved {_steps(examples['alternative'])}.",
                "How the answer would affect the evidence comparison",
            ]
        )
        for answer, branch in report["outcomes"].items():
            match = "the same" if branch["evidence"] == "same" else branch["evidence"]
            count = branch["shared"]
            noun = "history" if count == 1 else "histories"
            lines.append(f"  {answer.capitalize()} → {match} ({count:,} shared {noun})")
        lines.append("If the archive cannot answer, keep the evidence comparison uncertain.")
    if report["reason"] or report["question"]:
        lines.append(
            "Job numbers refer to the pinned list. Capture numbers are local to each desk."
        )
    lines.append("This comparison does not authorize a release.")
    return "\n".join(lines)
