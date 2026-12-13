"""Count late replies independently of the study's handcrafted release rules."""

import unittest
from collections import Counter
from unittest.mock import patch

from experiments.late import _BASE, _BEFORE, _flights, _measure, _outages, benchmark
from experiments.network import _render
from experiments.receiver.reader import replay
from premisewire import issue_reply, verify_reply


class LateStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = benchmark()

    def test_distinct_late_pairs_and_newer_controls(self):
        panel = self.results["late"]
        streams = {(_render(a), _render(b)) for a, b in _flights()}
        self.assertEqual(len(streams), 5 * 6 * 3)
        self.assertEqual(sum(a == b for a, b in streams), 5)
        self.assertEqual(panel["cases"]["replies"], len(streams) * 5)
        self.assertEqual(panel["controls"], {"newer_current": 450, "wrong_request_rejected": 450})
        self.assertEqual(
            panel["bytes"],
            {"reply": 199962, "bare_action": 22986, "trusted_sources_uncached": 1168500},
        )

    def test_independent_recursive_reader_agrees_on_live_evidence_and_verdicts(self):
        counts = Counter()
        for reviewed, latest in _flights():
            for node in _BASE:
                row = replay(_render(reviewed), _render(latest), node, [])
                if row["current"]:
                    counts["current"] += 1
                else:
                    counts["stale"] += 1
                    counts["stale_same_verdict"] += row["before"] == row["after"]
                    if row["before"] == "supported":
                        counts["stale_positive"] += 1
                        counts["stale_positive_now_unsupported"] += row["after"] != "supported"
        self.assertEqual(
            counts,
            dict(
                current=210,
                stale=240,
                stale_same_verdict=115,
                stale_positive=120,
                stale_positive_now_unsupported=58,
            ),
        )
        for key, value in counts.items():
            self.assertEqual(self.results["late"]["cases"][key], value)

    def test_snapshot_and_action_shortcuts_make_different_errors(self):
        panel = self.results["late"]
        snapshot, action = panel["snapshot"], panel["action"]
        self.assertEqual(snapshot["rechecks"], 450 - 5 * 5)
        self.assertEqual(snapshot["unnecessary"], 185)
        self.assertEqual(snapshot["missed_stale"], 0)
        self.assertEqual(action["rechecks"], 147)
        self.assertEqual(action["missed_stale"], 93)
        self.assertEqual(action["missed_stale_positive"], 36)
        self.assertEqual(action["missed_lost_support"], 0)
        # Unknown and conflict can switch while still calling for a pause.
        self.assertEqual(action["missed_changed_verdict"], 4)
        self.assertEqual(action["unnecessary"], 0)
        for row in self.results.values():
            expected = row["cases"]["stale"] + row["cases"]["blocked"]
            self.assertEqual(row["premisewire"], row["active_ids"])
            self.assertEqual(row["premisewire"]["rechecks"], expected)
            for metric, value in row["premisewire"].items():
                if metric != "rechecks":
                    self.assertEqual(value, 0)

    def test_unavailable_and_two_recoveries_of_the_same_replies(self):
        self.assertEqual(len(list(_outages())), 5 * 4)
        # Build reaches four readers including itself, QA reaches two,
        # QA with Release reaches three and Docs reaches only itself.
        blocked = 5 * (4 + 2 + 3 + 1)
        outage = self.results["outage"]
        self.assertEqual(outage["cases"]["blocked"], blocked)
        self.assertEqual(outage["cases"]["current"], 100 - blocked)
        for method in ("snapshot", "action", "active_ids", "premisewire"):
            self.assertEqual(outage[method]["missed_blocked"], 0)
            self.assertEqual(self.results["restored"][method]["rechecks"], 0)
        self.assertEqual(self.results["restored"]["cases"]["current"], 100)
        reissued = self.results["reissued"]
        self.assertEqual(reissued["cases"]["stale"], blocked)
        self.assertEqual(reissued["cases"]["stale_positive"], 29)
        self.assertEqual(reissued["action"]["missed_stale"], 26)
        self.assertEqual(reissued["action"]["missed_stale_positive"], 15)
        self.assertEqual(reissued["snapshot"]["unnecessary"], 50)

    def test_two_replacements_and_a_temporary_dispute_at_the_join(self):
        reviewed = _BASE | {"build": ("built", 1, "built")}
        replaced = reviewed | {"build": (*reviewed["build"], 3, "built")}
        restored = reviewed | {"build": (*reviewed["build"], "!built", 4)}
        pairs = list(_flights())
        self.assertIn((reviewed, replaced), pairs)
        self.assertIn((reviewed, restored), pairs)
        reply = issue_reply(_BEFORE, _render(reviewed), "coord", request="r1")
        self.assertEqual(reply["action"], "refresh")
        stale = _measure(reply, "coord", "r1", reviewed, replaced)
        self.assertEqual(stale["action"]["missed_stale_positive"], 1)
        current = _measure(reply, "coord", "r1", reviewed, restored)
        self.assertEqual(current["snapshot"]["unnecessary"], 1)
        self.assertEqual(current["premisewire"]["rechecks"], 0)

        # A shared source must appear once even though two paths reach coord.
        altered = verify_reply(
            reply,
            "coord",
            request="r1",
            before=_BEFORE,
            reviewed=_render(reviewed),
            latest=_render(replaced),
        )
        self.assertEqual(altered["origins"], ["build"])
        altered["origins"].append("build")
        with (
            patch("experiments.late.verify_reply", return_value=altered),
            self.assertRaisesRegex(RuntimeError, "delivery disagrees"),
        ):
            _measure(reply, "coord", "r1", reviewed, replaced)
