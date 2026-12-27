"""Guard the sender comparison independently of actual scheduler speeds."""

import unittest
from collections import Counter
from itertools import pairwise, permutations

from experiments.correction_backlog.trace import CALLERS
from experiments.correction_outbox import study
from experiments.correction_outbox.runner import METHODS, PROFILES, arrivals

FROZEN = "d0c5f1ff6591d6d83577da3e21471996585aba38fe84c13f40133ba37d89d7e7"


def sample():
    calls = []
    for i in range(216):
        wave, slot = divmod(i, 4)
        due = wave * 10_000_000
        calls.append([(slot + wave) % 4, due, due, due + 2, due + 3, due + 6, due + 9, [due + 1]])
    return dict(
        profile="paced",
        method="backoff",
        round=1,
        calls=calls,
        confirmed=216,
        recovered=216,
        cpu_ns=200,
        rss_bytes=500,
        full=0,
    )


class DeliveryStudyTests(unittest.TestCase):
    def test_reopen_and_verify_every_original_sequence_in_the_frozen_smoke_replay(self):
        self.assertEqual(
            study.study(),
            dict(
                study=FROZEN,
                checks=[
                    dict(profile=p, method=m, confirmed=12, recovered=12)
                    for p in PROFILES
                    for m in ("direct", "immediate", "fair", "backoff")
                ],
            ),
        )

    def test_same_actions_and_balanced_method_order_with_late_arrivals(self):
        design = list(study.design())
        self.assertEqual(len(design), 48)
        reference = {}
        for profile in PROFILES:
            pairs = []
            slow = Counter()
            for n in range(1, 5):
                order = [m for p, m, r in design if p == profile and r == n]
                self.assertCountEqual(order, METHODS)
                pairs.extend(pairwise(order))
                offers = arrivals(profile, n)
                self.assertEqual(Counter(o.caller for o in offers), dict.fromkeys(CALLERS, 54))
                slow.update(o.caller for o in offers if o.delay)
                packets = [o.packet for o in offers]
                self.assertEqual(len(set(packets)), 216)
                self.assertEqual(reference.setdefault(n, packets), packets)
                if profile == "followup":
                    for wave in range(6):
                        start = wave * 90_000_000
                        group = offers[wave * 36 : wave * 36 + 36]
                        self.assertEqual(
                            [o.due for o in group], [start] * 28 + [start + 5_000_000] * 8
                        )
                        self.assertEqual(
                            Counter(o.caller for o in group[28:]), dict.fromkeys(CALLERS, 2)
                        )
            self.assertCountEqual(pairs, permutations(METHODS, 2))
            self.assertEqual(slow, dict.fromkeys(CALLERS, 6))

    def test_confirmation_includes_collection_and_every_busy_offer(self):
        row = sample()
        row["calls"][0][-2] = 20_000_000
        row["calls"][1][3:] = [
            3_000_002,
            3_000_005,
            3_000_006,
            20_000_001,
            [1, 1_000_001, 3_000_001],
        ]
        score = study.metrics(row)
        self.assertEqual((score["retried"], score["extra"], score["retry_on_time"]), (1, 2, 0))
        self.assertEqual((score["first"], score["first_on_time"]), (215, 215))
        self.assertEqual(score["by_caller"], [54, 53, 54, 54])
        self.assertEqual((score["p99_ns"], score["max_ns"]), (9, 20_000_001))
        self.assertEqual((score["receiver_peak"], score["sender_peak"]), (4, 6))
        row["calls"][1][-1][-1] -= 1
        self.assertRaises(ValueError, study.metrics, row)

    def test_invalid_delivery_sequences_and_capacities_fail_closed(self):
        row = sample()
        self.assertRaises(ValueError, study.summarize, [row])
        for change in [
            dict(confirmed=215),
            dict(recovered=215),
            dict(method="direct"),
            dict(full=-1),
        ]:
            self.assertRaises(ValueError, study.metrics, dict(row, **change))
        for field, bad in enumerate((3, 1, 2, 0, 8, 10, 4, [])):
            row = sample()
            row["calls"][0][field] = bad
            self.assertRaises(ValueError, study.metrics, row)
        for count, method in ((8, "fair"), (20, "immediate"), (68, "backoff")):
            row = sample()
            for c in row["calls"][:count]:
                c[6] = 200_000_000
                if method != "backoff":
                    c[5] = c[6] - 1
            self.assertRaises(ValueError, study.metrics, dict(row, method=method))
