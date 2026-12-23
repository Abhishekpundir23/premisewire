"""Count compatible save histories under at most two pair comparisons."""

from collections import Counter, defaultdict
from functools import cache, lru_cache
from itertools import combinations, product
from math import prod

from .build_review import _evidence, _orders
from .model import WireError
from .protocol import _hash

_RELATIONS = ("before", "together", "after")


def _order(a, b):
    return "before" if a < b else "after" if a > b else "together"


@cache
def _extensions(batches, remaining):
    # Remove the last labelled job to recover its unique predecessor. It
    # joined an existing batch or formed a new one in one of the gaps.
    if not remaining:
        return 1
    return batches * _extensions(batches, remaining - 1) + (batches + 1) * _extensions(
        batches + 1, remaining - 1
    )


@lru_cache(maxsize=512)
def _restricted(width, marked, checks):
    # Up to four jobs are mentioned, even when the interval contains 16.
    # Each surjective rank assignment is one ordered partition of those jobs.
    total = 0
    for ranks in product(range(marked), repeat=marked):
        batches = max(ranks) + 1
        if len(set(ranks)) != batches:
            continue
        if all(_order(ranks[i], ranks[j]) == answer for i, j, answer in checks):
            total += _extensions(batches, width - marked)
    return total


def _block(width, checks):
    if not checks:
        return _orders(width)
    # Cache just the comparison pattern, independent of job identities.
    labels = {}
    local = []
    for i, j, answer in checks:
        x = labels.setdefault(i, len(labels))
        y = labels.setdefault(j, len(labels))
        local.append((x, y, answer))
    return _restricted(width, len(labels), tuple(local))


def _counter(ranks, fixed=False):
    widths = Counter(ranks.values())

    def count(*checks):
        within = defaultdict(list)
        for i, j, answer in checks:
            x, y = ranks[i], ranks[j]
            if x != y or fixed:
                if _order(x, y) != answer:
                    return 0
            else:
                within[x].append((i, j, answer))
        if fixed:
            return 1
        return prod(_block(size, within[rank]) for rank, size in widths.items())

    return count


def _choose(prior, a, b):
    # Uncertain evidence implies identical decisive job sets and at least
    # one common order. The joint ranks then form a chain refining both.
    desks = {"left": a, "right": b}
    ranks = {i: (a.first[i], b.first[i]) for i in a.first}
    shared = _counter(ranks, any(d.pin["mode"] == "commits" for d in desks.values()))
    counts = {side: _counter(d.first) for side, d in desks.items()}
    original = prior["updated"]
    first = prior["question"]
    known = (*first["jobs"], prior["answer"])
    best = None
    candidates = 0
    # Remaining ties go to the lowest job numbers, then the left desk.
    for i, j in combinations(sorted(ranks), 2):
        for side, desk in desks.items():
            t = desk.first[i]
            if desk.pin["mode"] != "snapshots" or t != desk.first[j]:
                continue
            same = side == first["side"]
            additional = len({i, j}.difference(first["jobs"])) if same else 2
            if not additional:
                continue
            candidates += 1
            outcomes = {}
            settled = mass = 0
            for answer in _RELATIONS:
                check = (i, j, answer)
                branch = {k: original[k] for k in desks}
                branch[side] = counts[side](known, check) if same else counts[side](check)
                common = shared(known, check)
                evidence = _evidence(branch["left"], branch["right"], common)
                outcomes[answer] = dict(**branch, shared=common, evidence=evidence)
                if evidence != "uncertain":
                    settled += 1
                    mass += branch["left"] * branch["right"]
            score = settled, mass, -additional
            if best is None or score > best:
                best = score
                selected = dict(side=side, jobs=[i, j], interval=[t - 1, t])
                choice = dict(question=selected, additional=additional, outcomes=outcomes)
    if best is None:
        raise WireError("no further question for this build comparison")
    return dict(
        format="premisewire/build-followup/1",
        first=_hash(prior),
        original=original,
        candidates=candidates,
        **choice,
    )
