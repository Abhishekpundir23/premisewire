"""Try every combination of changed local states in the release study."""

import unittest
from collections import Counter
from itertools import combinations

from experiments.network import _OUTAGES, _SCOPE, _cases, _render, _replay
from premisewire import WireError, capture_network, explain_network

# Each source has exactly one relevant atom. Replacing a source's entire
# history therefore switches only this atom, including along shared paths.
_ATOM = {"build": "built", "release": "signed", "qa": "tested", "docs": "published"}


def _signs(history, atom):
    retired = {ev for ev in history if isinstance(ev, int)}
    return {
        ev for seq, ev in enumerate(history, 1) if seq not in retired and ev in (atom, "!" + atom)
    }


def _solve(start, end, target):
    labels = {
        f"{node}:{atom}": node
        for node, atom in _ATOM.items()
        if node in _SCOPE[target] and _signs(start[node], atom) != _signs(end[node], atom)
    }
    names = sorted(labels)
    initial, final = (_replay(logs)[1][target] for logs in (start, end))
    groups = []
    for size in range(len(names) + 1):
        for subset in combinations(names, size):
            histories = start | {labels[k]: end[labels[k]] for k in subset}
            if _replay(histories)[1][target] == final and (not groups or len(groups[0]) == size):
                groups.append(list(subset))
    if initial == final:
        groups = []
    return dict(
        node=target,
        before=initial,
        after=final,
        changed=names,
        minimum=True,
        sets=groups,
        total=len(groups),
        truncated=False,
    )


class NetworkExplanationTest(unittest.TestCase):
    def test_against_all_2700_substitutions_and_460_blocked_targets(self):
        stats = Counter()
        for missing in ((), *_OUTAGES):
            for start, end in _cases(missing):
                s, t = _render(start), _render(end)
                a = capture_network(s)["fingerprint"]
                b = capture_network(t, unavailable=missing)["fingerprint"]
                for target, scope in _SCOPE.items():
                    if scope.intersection(missing):
                        with self.assertRaisesRegex(WireError, "unavailable"):
                            explain_network(s, t, target, unavailable=missing)
                        stats["blocked"] += 1
                        continue
                    expected = _solve(start, end, target)
                    expected.update(before_snapshot=a, after_snapshot=b)
                    got = explain_network(s, t, target, unavailable=missing)
                    self.assertEqual(got, expected, (start, end, missing, target))
                    stats["subsets"] += 2 ** len(got["changed"])
                    stats["changed"] += got["before"] != got["after"]
                    stats["tied"] += got["total"] > 1
                    stats["joint"] += any(len(group) > 1 for group in got["sets"])
        self.assertEqual(stats, dict(blocked=460, subsets=2700, changed=728, tied=60, joint=32))
