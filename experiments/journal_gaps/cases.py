"""Two reviewers of a build, using the same checkout policy as the original comparison."""

from hashlib import sha256
from itertools import permutations, product

from premisewire import canonical

from ..journal_comparison.cases import Case, _desk, _save, baseline, cases
from ..visibility.reference import partitions

START = _save('reviewer:1 + approved "Approved."', 'runner:1 + tests.pass "Tests passed."')
DISPUTE = 'runner:2 + !tests.pass "Disputed pass."'
HOLD = 'security:1 + hold "Review the package."'
CLEAR = 'security:2 - security:1 "Package cleared."'


def _pair(name, qa, release):
    policy, left, a = _desk("qa", (START, *qa))
    _, right, b = _desk("release", (START, *release))
    return Case(name, policy, "release.ready", left, right, baseline(left, right), a, b)


def histories():
    """Permute, cut, collapse ties and label gaps before crossing the desks."""
    seen = set()
    for order in permutations((DISPUTE, HOLD, CLEAR)):
        if order.index(HOLD) > order.index(CLEAR):
            continue
        for split in partitions(order):
            groups = tuple(tuple(sorted(group)) for group in split)
            if groups in seen:
                continue
            seen.add(groups)
            for flags in product((False, True), repeat=len(groups)):
                yield tuple(_save(*g, gap=f) for g, f in zip(groups, flags, strict=True))


def controls():
    second = 'security:3 + hold "Check the signature."'
    signed = 'security:4 - security:3 "Signature confirmed."'
    pulse = 'monitor:1 + heartbeat "Up."'
    retire = 'monitor:2 - monitor:1 "Probe ended."'
    mixed = (_save(HOLD, pulse, gap=True), _save(CLEAR, retire, gap=True))
    visible = (_save(HOLD), _save(CLEAR))
    yield _pair(
        "two_gaps", (_save(HOLD, CLEAR, gap=True), _save(second, signed, gap=True)), visible
    )
    yield _pair("mixed_vs_atomic", mixed, (_save(HOLD, CLEAR),))
    yield _pair("mixed_vs_visible", mixed, visible)
    yield _pair("pulse_only", (_save(pulse, retire, gap=True),), ())
    holds = tuple(f'security:{i} + hold "Hold {i}."' for i in range(1, 12))
    yield _pair("project", (_save(*holds[:7], pulse, retire, gap=True),), (_save(*holds[:7]),))
    exact = (_save(*holds[:9], gap=True),)
    over = (_save(*holds[:10], gap=True),)
    known = (_save(*holds[:10]),)
    yield _pair("limit", exact, (_save(*holds[:9]),))
    yield _pair("overflow", over, known)
    yield _pair("reversed", known, over)
    yield _pair("closing_differs", over, ())
    yield _pair("both_sides", over, over)
    for count in (10, 11):
        split = (_save(*holds[:5], gap=True), _save(*holds[5:count], gap=True))
        yield _pair(f"split_{count}", split, known)
    writers = (
        HOLD,
        DISPUTE,
        'reviewer:2 + approved "Duplicate approval."',
        'board:1 + waiver "Exception."',
        'board:2 + signed "Signed."',
    )
    yield _pair("four_writers", (_save(*writers, gap=True),), (_save(*writers),))


def samples():
    for pair in cases():
        yield "prior", pair
    for i, (qa, release) in enumerate(product(histories(), repeat=2)):
        yield "matrix", _pair(str(i), qa, release)
    for pair in controls():
        yield "controls", pair


def fingerprint(rows):
    inputs = [[name, c.name, c.left.pin, c.right.pin, c.goal] for name, c in rows]
    return sha256(canonical(inputs).encode()).hexdigest()


if __name__ == "__main__":
    print(fingerprint(samples()))
