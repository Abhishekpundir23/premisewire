"""Check visible-row accounting, delivery schedules and the job-derived oracle."""

import subprocess
import sys
import unittest
from collections import Counter
from hashlib import sha256
from unittest.mock import patch

from experiments import review_desk as study
from premisewire import canonical


class ReviewDeskStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = study.benchmark(details=True)
        cls.schedules = cls.report["schedules"]

    def test_every_prepared_row_is_checked_and_only_visible_rows_are_scored(self):
        totals = self.report["totals"]
        self.assertEqual(
            (len(self.schedules), totals["prepared"], totals["visible"]), (10, 162, 136)
        )
        rows = [r for g in self.schedules.values() for r in g["rows"]]
        self.assertEqual(len(rows), totals["prepared"])
        visible = [r for r in rows if r["visible"]]
        self.assertEqual(len(visible), totals["visible"])
        self.assertEqual(Counter(r["attention"] for r in visible), dict(new=67, open=68, clear=1))
        for method, flags, missed, repeats, wrong in [
            ("prepare", 43, 24, 0, 0),
            ("arrival", 73, 1, 7, 1),
            ("confirmed", 74, 0, 7, 0),
        ]:
            expected = [r["attention"] == "new" for r in visible]
            flagged = [r["labels"][method] == "new" for r in visible]
            paired = list(zip(expected, flagged, strict=True))
            self.assertEqual(
                (sum(flagged), paired.count((True, False)), paired.count((False, True))),
                (flags, missed, repeats),
            )
            self.assertEqual(
                totals["methods"][method],
                dict(flags=flags, missed=missed, repeats=repeats, wrong_reviewer_writes=wrong),
            )

    def test_partial_second_visit_is_reversed_and_saves_only_unseen_rows(self):
        group = self.schedules["partial"]
        first, second, third = (group["rows"][i : i + 20] for i in (0, 20, 40))
        self.assertEqual([r["visible"] for r in first], [True] * 5 + [False] * 15)
        self.assertEqual([r["id"] for r in second], [r["id"] for r in reversed(first)])
        self.assertEqual([r["labels"]["confirmed"] for r in second], ["new"] * 15 + ["open"] * 5)
        self.assertEqual([r["labels"]["prepare"] for r in second], ["open"] * 20)
        self.assertEqual([r["labels"]["confirmed"] for r in third], ["open"] * 20)
        self.assertEqual(group["deliveries"][1]["outcomes"], {"saved": 15, "duplicate": 5})

    def test_missing_request_and_missing_reply_have_different_costs(self):
        dropped = self.schedules["dropped"]
        retry = self.schedules["retry"]
        self.assertEqual(dropped["deliveries"][0]["outcomes"], {"dropped": 3})
        self.assertEqual(
            [r["outcomes"] for r in retry["deliveries"][:2]], [{"saved": 3}, {"duplicate": 3}]
        )
        self.assertEqual([r["visit"] for r in retry["deliveries"]], [1, 1, 2])
        costs = {name: g["methods"]["confirmed"]["repeats"] for name, g in self.schedules.items()}
        self.assertEqual(
            {k: v for k, v in costs.items() if v}, dict(dropped=3, reordered=1, advanced=3)
        )

    def test_old_tab_before_and_after_newer_confirmation(self):
        absent = self.schedules["advanced"]["deliveries"][0]
        self.assertEqual((absent["visit"], absent["after_visit"], absent["published"]), (1, 1, 3))
        self.assertEqual(absent["outcomes"], {"stale_head": 3})
        group = self.schedules["reordered"]
        self.assertEqual([r["visit"] for r in group["deliveries"]], [2, 1, 3, 4])
        self.assertEqual(group["deliveries"][1]["outcomes"], {"stale_head": 3})
        after = [r for r in group["rows"] if r["visit"] == 3]
        self.assertEqual([r["labels"]["confirmed"] for r in after], ["open"] * 3)
        self.assertEqual([r["labels"]["arrival"] for r in after], ["new", "open", "new"])

    def test_same_revision_changes_access_or_replaces_the_note(self):
        group = self.schedules["access"]
        self.assertEqual(group["confirmations"]["stale_access"], 1)
        rows = [r for r in group["rows"] if r["id"] == "note-0"]
        self.assertEqual({r["revision"] for r in rows}, {2})
        self.assertEqual(
            [r["reason"] for r in rows],
            ["changed", "denied", "denied", "unconfirmed", "changed", "changed"],
        )
        self.assertTrue(all(not r["changed"] for r in rows[1:4]))
        self.assertEqual(
            [r["labels"]["confirmed"] for r in rows], ["new", "new", "open", "new", "new", "open"]
        )
        replacement = self.schedules["replacement"]
        self.assertEqual(replacement["confirmations"]["stale_instance"], 1)
        rows = [r for r in replacement["rows"] if r["id"] == "note-0"]
        self.assertEqual([r["instance"] for r in rows], ["original", "replacement", "replacement"])
        self.assertEqual([r["labels"]["confirmed"] for r in rows], ["new", "new", "open"])

    def test_wrong_recipient_cannot_consume_another_reviewers_display(self):
        group = self.schedules["reviewers"]
        first, correct = group["deliveries"][:2]
        self.assertEqual(
            (first["sender"], first["reviewer"], first["outcomes"]),
            ("alice", "bob", {"wrong_reviewer": 1}),
        )
        self.assertEqual(correct["outcomes"], {"saved": 1})
        alice, hidden, bob, again = [r for r in group["rows"] if r["id"] == "note-0"]
        self.assertFalse(hidden["visible"])
        self.assertEqual([r["attention"] for r in [alice, bob, again]], ["new", "new", "open"])
        self.assertEqual(bob["labels"], dict(prepare="open", arrival="open", confirmed="new"))
        self.assertEqual(again["labels"]["confirmed"], "open")

    def test_desk_regressions_cannot_redefine_the_reference(self):
        real = study.ReviewDesk.prepare

        def wrong(desk, feed, **kwargs):
            rows = real(desk, feed, **kwargs)
            if kwargs["case_id"] == "partial":
                rows[-1]["attention"] = "open"  # An offscreen row still has to be correct.
            return rows

        with patch.object(study.ReviewDesk, "prepare", wrong):
            with self.assertRaisesRegex(ValueError, "unexpected desk decision for partial visit 1"):
                study.benchmark()

    def test_replay_is_deterministic_without_tickets_or_database_paths(self):
        command = [sys.executable, "-m", "experiments.review_desk"]
        raw = subprocess.check_output([*command, "--details"], timeout=30)
        self.assertEqual(raw, (canonical(self.report) + "\n").encode())
        self.assertNotIn(b"ticket", raw)
        self.assertNotIn(b".db", raw)
        self.assertEqual(
            sha256(raw).hexdigest(),
            "970aee3a3803c891b8ec044cc4af2ed2a21694c8d237afcbf265cbc8518a0c72",
        )
        summary = dict(
            totals=self.report["totals"],
            schedules={
                k: {name: v for name, v in group.items() if name not in ("rows", "deliveries")}
                for k, group in self.schedules.items()
            },
        )
        self.assertEqual(
            subprocess.check_output(command, timeout=30), (canonical(summary) + "\n").encode()
        )
