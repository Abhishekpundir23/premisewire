"""Count conflicts in a designed meeting by placing four venue messages into gaps."""

from collections import Counter
from itertools import combinations, combinations_with_replacement
from math import factorial


def _positive():
    # Place each sender's messages in four of twelve slots. At gap i,
    # exactly i messages have arrived. The condition is active after
    # messages 1, 3 and 4 of each sender.
    positions = range(1, 13)
    active = {
        slots: sum(1 << i for i in positions if slots[0] <= i < slots[1] or slots[2] <= i)
        for slots in combinations(positions, 4)
    }
    masks = Counter()
    for calendar in active:
        remaining = [i for i in positions if i not in calendar]
        for desk in combinations(remaining, 4):
            host = tuple(i for i in remaining if i not in desk)
            masks[active[calendar] & active[desk] & active[host]] += 1
    return masks


def _negative():
    # Place closures and their withdrawals in the 13 gaps. The withdrawal
    # gap is inclusive since the closure still holds just before withdrawal.
    masks = Counter()
    for a, b, c, d in combinations_with_replacement(range(13), 4):
        first = sum(1 << i for i in range(a, b + 1))
        second = sum(1 << i for i in range(c, d + 1))
        masks[first | second] += 1
    return masks


def expected(events):
    positive, negative = _positive(), _negative()
    orders = sum(positive.values()) * sum(negative.values())
    conflict = sum(
        p * n
        for support, p in positive.items()
        for closure, n in negative.items()
        if support & closure
    )
    if orders != factorial(16) // factorial(4) ** 4:
        raise ValueError("incomplete meeting counts")
    first = [e.id for e in events]
    # After calendar and desk finish, the last opportunity to deliver
    # both closure intervals without conflict ends just before host:3.
    clear = first[:10] + first[12:] + first[10:12]
    always = dict(result="always", count=str(orders), yes=first, no=None)
    return dict(
        orders=str(orders),
        positions=5**4,
        findings=dict(
            changed=always,
            returned=always,  # Four venue toggles force at least five runs over four statuses.
            evidence_only=always,  # Reaffirming any positive condition keeps its truth value.
            conflict=dict(result="sometimes", count=str(conflict), yes=first, no=clear),
        ),
    )
