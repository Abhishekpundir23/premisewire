"""Explicit application controls and use-time authority for the offline study."""

import unittest
from copy import deepcopy
from threading import Event, Thread

from experiments.contracts import METHODS, Slot, study, validate
from experiments.contracts.application import application
from experiments.contracts.scenarios import files, fixture, plans
from premisewire import WireError


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = study()

    def test_every_method_needs_an_authority_check_at_use(self):
        self.assertEqual(self.data["histories"], 72)
        self.assertEqual(len(self.data["rows"]), 192)
        for k in METHODS:
            self.assertEqual(
                self.data["methods"][k],
                dict(
                    calls=378,
                    bytes=6144,
                    median_ns=None,
                    stale_without_guard=6,
                    stale=0,
                    false_holds=0,
                ),
            )
        split = [r for r in self.data["rows"] if r["scenario"] == "split"]
        self.assertEqual(len(split), 6)
        for r in split:
            self.assertEqual(r["outcomes"], dict(app="checked", queue="checked", contract="reject"))
        self.assertTrue(
            all(not r["answers"] for r in self.data["rows"] if r["scenario"] != "aligned")
        )

    def test_live_withdrawal_between_verification_and_display(self):
        slot = Slot(dict(grant="both", epoch=1))
        read = Event()
        published = Event()
        outcomes = []

        def worker():
            old = slot.read()
            read.set()
            if published.wait(5):
                outcomes.append(slot.use(old, ["supported"]))

        agent = Thread(target=worker)
        agent.start()
        self.assertTrue(read.wait(5))
        slot.publish(dict(grant="none"))
        slot.publish(dict(grant="both", epoch=2))
        published.set()
        agent.join(6)
        self.assertEqual(outcomes, [False])
        self.assertFalse(slot.used)
        self.assertTrue(slot.use(slot.read(), ["unknown"]))

    def test_application_control_checks_captures_opening_and_policy(self):
        trial = next(plans())
        store = files()
        initial = deepcopy(trial.sent)
        initial.update(initial.pop("contract"))
        initial.pop("wire")
        for target in ("policy", "opening", "expected", "capture"):
            host, feed = deepcopy(initial), deepcopy(trial.before)
            if target == "opening":
                host["opening"]["digest"] = "0" * 64
            elif target == "expected":
                host["expected"] = "0" * 64
            elif target == "capture":
                feed["samples"][0]["fingerprint"] = "0" * 64
            loader = store.__getitem__ if target != "policy" else lambda _: b""
            with self.assertRaises(WireError):
                application(lambda host=host: host, lambda feed=feed: feed, loader, fixture)

    def test_cannot_substitute_a_wrong_count_or_status(self):
        for key in ("stale", "false_holds", "median_ns", "bytes", "calls"):
            saved = deepcopy(self.data)
            saved["methods"]["app"][key] = True
            with self.assertRaises(ValueError):
                validate(saved)
        saved = deepcopy(self.data)
        saved["rows"][0]["answers"] = []
        with self.assertRaises(ValueError):
            validate(saved)
