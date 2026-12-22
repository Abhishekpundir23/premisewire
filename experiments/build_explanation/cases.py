"""Frozen, synthetic pairs of capture histories for a single build attempt."""

from hashlib import sha256
from itertools import product

from premisewire import canonical

from ..build_review.cases import capture, desk
from ..build_review.cases import pairs as earlier_pairs

STAMP = "ba22db3f60c61ae22c0fa3ba506b8eb0d4f800b7c7ad4fbd46326095f3c14f3c"


def _orders(n):
    for order in product(range(1, n + 1), repeat=n):
        if set(order) == set(range(1, max(order) + 1)):
            yield order


def _frames(order):
    return [
        capture("".join("S" if rank <= step else "Q" for rank in order))
        for step in range(max(order) + 1)
    ]


def pairs():
    yield from earlier_pairs()
    # A desk may know that results arrived together or only have a snapshot.
    views = [desk(_frames(r), mode) for r in _orders(3) for mode in (False, True)]
    for i, (a, b) in enumerate(product(views, repeat=2)):
        yield "orders", f"order-{i}", a, b
    for i, order in enumerate(_orders(4)):
        frames = _frames(order)
        yield "recorded", f"four-{i}", desk(frames, True), desk([frames[0], frames[-1]], False)


def stamp(samples):
    return sha256(canonical(samples).encode()).hexdigest()


if __name__ == "__main__":
    print(stamp(list(pairs())))
