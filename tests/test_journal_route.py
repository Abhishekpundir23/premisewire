"""The receiver can budget a request, but unseen records can change its value."""

import shutil
import unittest
from itertools import permutations
from unittest.mock import patch

from experiments.journal_route import PROFILES, accept, study, timing
from experiments.journal_route.ambiguity import demonstrate, pair
from experiments.journal_route.cases import cases
from experiments.journal_route.select import choose
from premisewire import Journal, WireError, parse


def desk(first, second=None):
    source = f"""wire 1 pilot
source inbox signed
source store copied
inbox:1 + signed "{first}"
"""
    if second is not None:
        source += f'store:1 + copied "{second}"\n'
    policy, events = parse(source)
    cuts = [dict(kind="commit", events=[e.id]) for e in events]
    return Journal(policy, "desk"), Journal(policy, "shelf", events, boundaries=cuts)


class ChoiceTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "requires Node.js 22 or later")
    def test_frozen_choice_bytes_and_refusals_across_peers(self):
        report = study()
        self.assertEqual(
            report["digest"], "37f181495d81ad834dbfdd0a5558104ce29a3b642d81f85290dd97849ce58912"
        )
        self.assertEqual(
            (
                report["deliveries"],
                report["retries"],
                report["competing_refusals"],
                report["sender_refusals"],
            ),
            (72, 72, 144, 18),
        )
        self.assertEqual(
            [sum(routes[i] == "partial" for routes in report["routes"].values()) for i in range(4)],
            [8, 6, 7, 0],
        )

    def test_only_new_records_count_and_blocks_restart_at_each_record(self):
        for left, right, n in (
            ("a" * 63, "b" * 63, 0),
            ("文" * 22, "a" * 64, 2),
            ("a" * 128, "a" * 65, 1),
            ("a" * 24 + "b" * 16 + "c" * 24, "d" * 24 + "b" * 16 + "e" * 24, 1),
        ):
            opening, local = desk(left, right)
            decision = choose(opening, local, mbps=1, delay_us=0)
            self.assertEqual(decision.credit, n * 32)
            self.assertEqual(decision.delay, 19)
            self.assertEqual(decision.request, b"")
            self.assertEqual(decision.overhead, len(opening.inventory(local)) + 69 + 10 + 64)
        before = Journal(
            local._log.policy, "desk", local.events[:1], boundaries=local.boundaries[:1]
        )
        self.assertEqual(choose(before, local, **PROFILES[0]).credit, 32)

    def test_tie_and_fractional_byte_use_inline_without_disclosing_inventory(self):
        _, opening, _, local = next(pair())
        known = choose(opening, local, mbps=1, delay_us=0)
        self.assertEqual(known.request, opening.inventory(local))
        tie = (known.credit - known.overhead) * 8 - 150
        for extra in (-7, 0, 1, 8):
            row = choose(opening, local, mbps=1, delay_us=tie + extra)
            self.assertEqual(row.route, "inline")
            self.assertEqual(row.request, b"")
        self.assertEqual(choose(opening, local, mbps=1, delay_us=tie - 8).route, "partial")

    def test_no_progress_and_unavailable_emit_nothing(self):
        opening, local = desk("checked")
        for cache in (local, None, opening):
            decision = choose(local, cache, mbps=10000, delay_us=10000000)
            self.assertEqual(
                (decision.route, decision.request, decision.credit, decision.overhead),
                ("inline", b"", 0, 0),
            )

    def test_invalid_inputs_and_older_fork_never_degrade_to_inline(self):
        opening, local = desk("checked")
        _, fork = desk("forked")
        for wrong in (None, True, 0, -1, 10001, 10.5):
            with self.assertRaises(WireError):
                choose(opening, local, mbps=wrong, delay_us=0)
        for wrong in (None, False, -1, 10000001, 2.5, "2"):
            with self.assertRaises(WireError):
                choose(opening, local, mbps=10, delay_us=wrong)
        for left, right in ((local, fork), (opening, []), (object(), None)):
            with self.assertRaises(WireError):
                choose(left, right, **PROFILES[-1])

    def test_route_cannot_be_switched_by_a_valid_reply(self):
        _, opening, end, local = next(pair())
        request = opening.inventory(local)
        frame, suffix = end.supply(opening, request)
        with self.assertRaises(WireError):
            accept(opening, local, b"", (frame, b""), end.pin)
        with self.assertRaises(WireError):
            accept(opening, local, request, (end.update(opening.pin), b""), end.pin)
        with self.assertRaises(ValueError):
            accept(opening, local, b"", (end.update(opening.pin), suffix), end.pin)

    def test_same_view_opposite_compressed_byte_winners(self):
        data = demonstrate()
        self.assertEqual(data["route"], "partial")
        shared, different = data["cases"]["shared"], data["cases"]["different"]
        self.assertLess(shared["inline"], shared["partial"])
        self.assertGreater(different["inline"], different["partial"])

    def test_study_charges_request_wait_and_stops_after_a_refusal(self):
        item = next(cases())
        with patch.object(timing, "_wait", return_value=17) as delay:
            sizes, sample = timing._trial(item, "ask", PROFILES[1])
            self.assertEqual(sample["wait"], 51)
            self.assertEqual(
                [call.args[0] for call in delay.call_args_list],
                [sizes["request"] * 800, 2000000, (sizes["frame"] + sizes["suffix"]) * 800],
            )
        failed = timing.failures(item, "ask", PROFILES[1])
        self.assertEqual(failed["rejected"] - failed["rejected_retry"], sizes["request"])
        self.assertGreater(failed["abandoned"], 0)
        self.assertEqual(timing.failures(item, "inline", PROFILES[1])["abandoned"], 0)

    def test_balanced_orders_and_paired_differences(self):
        self.assertEqual(sorted(timing.ORDERS), sorted(permutations(timing.METHODS)))
        row = {
            "samples": [
                {"ns": {"inline": {"wall": a}, "choose": {"wall": b}}}
                for a, b in ((11, 10), (12, 5), (100, 101))
            ]
        }
        self.assertEqual(timing.difference(row, "inline"), 1)
        with patch.object(timing, "sleep"):
            cost = timing.sweep(next(cases()), PROFILES[0])
        self.assertEqual(len(cost["samples"]), 6)
        self.assertEqual(cost["transfers"]["choose"], cost["transfers"]["inline"])
        self.assertEqual(timing.summarize([cost])["requests"], 0)
