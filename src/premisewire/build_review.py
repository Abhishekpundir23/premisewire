"""Compare two authorized capture histories of one GitHub Actions attempt offline."""

from collections import Counter
from dataclasses import dataclass
from functools import cache
from itertools import combinations
from math import prod

from .github import _relation, _restore
from .journal import Journal
from .journal_gaps import analyze_gaps
from .model import WireError
from .protocol import MAX_PACKET, _hash, canonical, decode

MAX_BUILD_REVIEW = 1 << 20
MAX_BUILD_CONTEXT = 1 << 20
MAX_CAPTURES = 256
_SCOPE = ("repository", "workflow_id", "run_id", "attempt", "sha")


def _copy(value, limit, label):
    """Take a bounded JSON snapshot before relying on fields from the caller."""
    try:
        raw = canonical(value).encode()
        if len(raw) <= limit:
            clean = decode(raw)
            if value == clean:
                return clean
    except (TypeError, ValueError, RecursionError):
        pass
    raise WireError(f"invalid or oversized {label}")


@dataclass
class _History:
    pin: dict
    last: dict
    journal: Journal
    publications: list[int]
    first: dict[int, int]

    def summary(self):
        states = [job["state"] for job in self.last["jobs"].values()]
        return dict(
            mode=self.pin["mode"],
            samples=len(self.pin["fingerprints"]),
            publications=self.publications,
            run_status=self.last["run_status"],
            run_conclusion=self.last["run_conclusion"],
            unresolved=[i for i, state in enumerate(states, 1) if state == "unknown"],
            blockers=[i for i, state in enumerate(states, 1) if state == "refuted"],
        )


def _history(side, records, mode):
    if mode not in ("commits", "snapshots"):
        raise WireError(f"expected commits or snapshots for the {side} history")
    if type(records) is not list or not 2 <= len(records) <= MAX_CAPTURES:
        raise WireError(f"expected 2 to {MAX_CAPTURES} captures on the {side}")
    previous = None
    fingerprints, groups, publications = [], [], []
    known = set()
    first = {}
    for number, record in enumerate(_copy(records, MAX_PACKET, f"{side} history"), 1):
        where = f"{side} capture {number}"
        try:
            current, (policy, events) = _restore(record)
        except WireError:
            raise WireError(f"invalid {where}, check the capture and its fingerprint") from None
        if any(job["id"] is None for job in current["jobs"].values()):
            raise WireError(f"{where} is missing a required job")
        if previous is None:
            if events:
                raise WireError(f"{where} needs an earlier opening before any decisive results")
        else:
            if current["attempt"] != previous["attempt"]:
                raise WireError(f"{where} changes the attempt, use compare-github for reruns")
            try:
                _relation(previous, current)
            except WireError:
                raise WireError(
                    f"{where} changes the run, job selection or prior results"
                ) from None

        # Each selected job can become decisive once per attempt. _relation
        # forbids replacement or regression, so every earlier event survives.
        added = [event.id for event in events if event.id not in known]
        if added:
            kind = "commit" if mode == "commits" else "gap"
            groups.append(dict(kind=kind, events=added))
            publications.append(number)
            known.update(added)
            # _restore returns the selected jobs in canonical position order.
            for position, job in enumerate(current["jobs"].values(), 1):
                if job["state"] != "unknown":
                    first.setdefault(position, number)
        # Retain even a duplicate or a phase-only change in the trusted order.
        fingerprints.append(current["fingerprint"])
        previous = current
    journal = Journal(policy, side, events, boundaries=groups)
    return _History(
        dict(mode=mode, fingerprints=fingerprints), previous, journal, publications, first
    )


def _pair(left, right, left_mode, right_mode):
    a = _history("left", left, left_mode)
    b = _history("right", right, right_mode)
    x, y = a.last, b.last
    if any(x[k] != y[k] for k in _SCOPE) or x["jobs"].keys() != y["jobs"].keys():
        raise WireError("both histories must select the same workflow run, attempt and jobs")
    if (
        x["run_status"] == y["run_status"] == "completed"
        and x["run_conclusion"] != y["run_conclusion"]
    ):
        raise WireError("the completed run has conflicting conclusions")
    # There is no common clock. Check identity and immutable results across
    # the two closing views without imposing an order on the collectors.
    for name, job in x["jobs"].items():
        other = y["jobs"][name]
        if job["id"] != other["id"]:
            raise WireError("a selected job has different identifiers across the two histories")
        if job["status"] == other["status"] == "completed" and job != other:
            raise WireError("a completed job has conflicting results across the two histories")
    context = dict(
        format="premisewire/build-context/1",
        **{k: x[k] for k in _SCOPE},
        required=sorted(x["jobs"]),
        left=a.pin,
        right=b.pin,
    )
    if len(canonical(context).encode()) > MAX_BUILD_CONTEXT:
        raise WireError("the build context exceeds 1 MiB")
    return context, a, b


@cache
def _orders(n):
    """Ordered partitions of n distinct jobs, counting ties as one save."""
    # From k existing saves, add to any save or insert a new one in k+1 places.
    counts = [1]
    for _ in range(n):
        next_counts = [0] * (len(counts) + 1)
        for k, paths in enumerate(counts):
            next_counts[k] += k * paths
            next_counts[k + 1] += (k + 1) * paths
        counts = next_counts
    return sum(counts)


def _ways(ranks):
    return prod(_orders(size) for size in Counter(ranks).values())


def _ranks(history):
    return {
        key: number
        for number, group in enumerate(history.journal.boundaries)
        for key in group["events"]
    }


def _shared(a, b, fixed_a, fixed_b):
    # The same ID on both desks necessarily denotes the same event after
    # _pair checks the job IDs and terminal results under this fixed policy.
    if a.keys() != b.keys():
        return 0
    for x, y in combinations(a, 2):
        dx, dy = a[x] - a[y], b[x] - b[y]
        if dx * dy < 0:
            return 0  # required in opposite orders
        if (fixed_a and dx == 0 and dy != 0) or (fixed_b and dy == 0 and dx != 0):
            return 0  # a recorded tie cannot be broken
    if fixed_a or fixed_b:
        return 1
    # Without inversions, pairs of ranks form a chain. Only events tied
    # on both desks can be ordered or grouped freely within that chain.
    return _ways((a[key], b[key]) for key in a)


def _evidence(x, y, shared):
    return "different" if not shared else "same" if x == y == 1 else "uncertain"


def _exact(left, right):
    """Solve this monotone checks.pass policy even beyond the generic path limit."""
    a, b = _ranks(left), _ranks(right)
    fixed_a, fixed_b = left.pin["mode"] == "commits", right.pin["mode"] == "commits"
    x = 1 if fixed_a else _ways(a.values())
    y = 1 if fixed_b else _ways(b.values())
    shared = _shared(a, b, fixed_a, fixed_b)
    # Every job contributes at most once. A failure cannot be withdrawn,
    # and an all-pass verdict requires all jobs to have completed.
    verdict = "same" if left.last["status"] == right.last["status"] else "different"
    evidence = _evidence(x, y, shared)
    return dict(verdict=verdict, evidence=evidence, left=x, right=y, shared=shared)


def pin_build(
    left: list[dict],
    right: list[dict],
    *,
    left_mode: str = "snapshots",
    right_mode: str = "snapshots",
) -> dict:
    """Record an independently trusted pair of collector histories and their modes."""
    return _pair(left, right, left_mode, right_mode)[0]


def _authorized(left, right, expected):
    """Reconstruct the evidence journals only for the host's exact ordered inputs."""
    host = _copy(expected, MAX_BUILD_CONTEXT, "build context")
    try:
        modes = host["left"]["mode"], host["right"]["mode"]
    except (TypeError, KeyError):
        raise WireError("expected a pinned context for both build histories") from None
    context, a, b = _pair(left, right, *modes)
    # Canonical equality distinguishes booleans from integer IDs.
    if canonical(context) != canonical(host):
        raise WireError("build histories do not match the trusted context")
    return context, a, b


def review_build(left: list[dict], right: list[dict], *, expected: dict) -> dict:
    """Reconstruct the evidence journals only for the host's exact ordered inputs."""
    context, a, b = _authorized(left, right, expected)
    analysis = analyze_gaps(
        a.journal, b.journal, "checks.pass", left_target=a.journal.pin, right_target=b.journal.pin
    )
    changed = [
        i
        for i, name in enumerate(context["required"], 1)
        if a.last["jobs"][name] != b.last["jobs"][name]
    ]
    return dict(
        format="premisewire/build-review/1",
        context=_hash(context),
        left=a.summary(),
        right=b.summary(),
        changed=changed,
        analysis=analysis,
        exact=_exact(a, b),
    )


def verify_build_review(
    data: bytes, left: list[dict], right: list[dict], *, expected: dict
) -> dict:
    """Accept only an exact report recalculated from two local histories and their pins."""
    if type(data) is not bytes or len(data) > MAX_BUILD_REVIEW:
        raise WireError("expected a build review packet of at most 1 MiB")
    result = review_build(left, right, expected=expected)
    if canonical(result).encode() != data:
        raise WireError("build review differs from the checked capture histories")
    return result


def render_build_review(data: bytes, left: list[dict], right: list[dict], *, expected: dict) -> str:
    """Describe the checked result without printing job names, IDs or evidence text."""
    report = verify_build_review(data, left, right, expected=expected)
    analysis = report["analysis"]
    observed = analysis["observed"]
    lines = ["Build review for checks.pass"]

    def numbers(indices):
        return ", ".join(map(str, indices))

    for side in ("left", "right"):
        row = report[side]
        title = side.title()
        label = "recorded commits" if row["mode"] == "commits" else "snapshots"
        lines.append(
            f"{title} selected checks are {observed[side]['after']} "
            f"after {row['samples']} captures using {label}."
        )
        if row["run_status"] != "completed":
            lines.append("  The overall workflow has not finished.")
        elif row["run_conclusion"] != "success":
            lines.append("  The overall workflow did not succeed.")
        else:
            lines.append("  The overall workflow succeeded.")
        if row["publications"]:
            lines.append(f"  New evidence at capture positions {numbers(row['publications'])}.")
        for key, note in (("blockers", "Blocking"), ("unresolved", "Unresolved")):
            if row[key]:
                lines.append(f"  {note} job positions in the pinned list are {numbers(row[key])}.")
    if report["changed"]:
        lines.append(f"Closing job records differ at positions {numbers(report['changed'])}.")
    for key in ("verdict", "evidence"):
        result = report["exact"][key]
        label = "the same" if result == "same" else result
        lines.append(f"{key.title()} history is {label}.")
    counts = report["exact"]
    lines.append(
        f"Possible evidence histories include {counts['left']:,} on the left, "
        f"{counts['right']:,} on the right and {counts['shared']:,} in common."
    )
    if None in analysis["schedules"].values():
        lines.append(
            "The general search exceeded its limit. The single-attempt rule gives exact counts."
        )
    if counts["evidence"] == "uncertain":
        lines.append("Check the original save boundaries before assuming the histories agree.")
    lines.append("These captures describe selected checks. They do not authorize a release.")
    return "\n".join(lines)
