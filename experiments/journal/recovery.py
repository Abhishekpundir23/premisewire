"""Discard a delivery reply and reopen each persistent reviewer before retrying."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import Journal, JournalStore

from ..visibility.reference import Reference, boundaries, pairs
from .schedules import RECEIVER, checked, pins, reject, require


def recover(fixtures):
    counts = Counter()
    with TemporaryDirectory() as folder:
        for case in fixtures:
            ref = Reference(case)
            events = tuple(ref.events.values())
            groups = pairs(events)
            opening = events[: -len(groups[-1])]
            start = Journal(ref.policy, RECEIVER, opening, boundaries=boundaries(groups[:-1]))
            source = Journal(ref.policy, RECEIVER, events, boundaries=boundaries(groups))
            expected, _ = ref.report((), boundaries(groups))
            target = pins(RECEIVER, expected)[-1]
            for mode, cache in (("delta", None), ("cached", events)):
                path = Path(folder) / f"{ref.name}-{mode}.sqlite"
                store = JournalStore(path, ref.policy, RECEIVER)
                if opening:
                    store.apply(start.update(), target=start.pin)
                wire = source.update(start.pin, cached=cache is not None)
                reject(store.apply, wire[:-1], target=target, cache=cache)
                require(store.read().pin == start.pin, "truncated update advanced reviewer")
                store.apply(wire, target=target, cache=cache)
                # Lose the reply. A fresh handle must recover the entire journal before retry.
                restart = JournalStore(path, ref.policy, RECEIVER)
                checked(restart.read(), ref.goal, expected, events)
                checked(restart.apply(wire, target=target, cache=cache), ref.goal, expected, events)
                reject(restart.apply, wire[:-1], target=target, cache=cache)
                checked(JournalStore(path, ref.policy, RECEIVER).read(), ref.goal, expected, events)
                counts.update(
                    updates=1, retries=1, rejected_truncations=2, saved_openings=bool(opening)
                )
                counts[mode + "_retry_bytes"] += len(wire)
    return counts
