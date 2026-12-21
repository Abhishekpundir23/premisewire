"""Check both bookstore alternatives against the original event-list reader."""

import json
import unittest
from contextlib import redirect_stdout
from io import StringIO

from examples import journal_prefix_demo as demo
from experiments.journal_partial import inventory, receive
from premisewire import Journal, Watch, WireError, canonical, parse


def output(*args):
    with redirect_stdout(StringIO()) as stream:
        demo.main(args)
    return stream.getvalue()


class BookstorePickup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = cls.data = json.loads(output("--json"))
        policy, _ = parse(data["source"])
        cls.opening = Journal(policy, data["receiver"]).apply(
            bytes.fromhex(data["opening"]), target=data["since"]
        )
        cls.counter = Journal(policy, data["local_receiver"])
        cls.local = cls.counter.apply(bytes.fromhex(data["local"]), target=data["local_pin"])
        cls.frame = bytes.fromhex(data["frame"])

    def test_same_save_order_has_two_competing_withdrawals(self):
        self.assertEqual(inventory(self.opening, self.local).decode(), self.data["inventory"])
        cases = self.data["cases"]
        self.assertEqual(set(cases), {"receipt", "shelf"})
        self.assertEqual(len(cases["receipt"]["suffix"]), len(cases["shelf"]["suffix"]))
        self.assertNotEqual(cases["receipt"]["suffix"], cases["shelf"]["suffix"])
        current = Watch(self.opening, ["pickup"])
        for key, withdrawal, verdict in (
            ("receipt", "desk:2", "supported"),
            ("shelf", "desk:1", "refuted"),
        ):
            with self.subTest(correction=key):
                case = cases[key]
                packet = bytes.fromhex(case["suffix"])
                end = receive(self.opening, self.local, self.frame, packet, case["pin"])
                trial = self.opening.apply_partial(
                    self.frame, local=self.local, suffix=packet, target=case["pin"]
                )
                self.assertEqual(trial.update(), end.update())
                self.assertEqual(
                    (case["withdrawal"], end.events[-1].value), (withdrawal, withdrawal)
                )
                self.assertEqual(case["evidence"], end.events[-1].evidence)
                _, report = current.advance(end.update(self.opening.pin), target=end.pin)
                self.assertEqual(case["report"], report)
                answer = report["answers"]["pickup"]
                self.assertEqual(answer["before"], "supported")
                self.assertEqual(answer["after"], verdict)
                self.assertEqual(answer["findings"]["conflict"], "yes")
                self.assertEqual(
                    answer["findings"]["returned"], "yes" if key == "receipt" else "no"
                )
                self.assertEqual([s["events"] for s in report["steps"]], [["desk:2"], ["desk:3"]])
                self.assertEqual(case["accepted"], key == "receipt")
                self.assertEqual(end.pin == self.data["target"], case["accepted"])
        with self.assertRaises(WireError):
            receive(
                self.opening,
                self.local,
                self.frame,
                bytes.fromhex(cases["shelf"]["suffix"]),
                demo.TARGET,
            )

    def test_advanced_snapshot_does_not_authenticate_the_original_retry(self):
        retry = self.data["retry"]
        advanced = self.counter.apply(
            bytes.fromhex(retry["advanced"]), target=retry["advanced_pin"]
        )
        self.assertEqual(advanced.events[:-1], self.local.events)
        packet = bytes.fromhex(self.data["cases"]["receipt"]["suffix"])
        saved = receive(self.opening, self.local, self.frame, packet, demo.TARGET)
        self.assertEqual(advanced.events, saved.events[1:])
        with self.assertRaises(WireError):
            receive(saved, advanced, self.frame, packet, demo.TARGET)
        self.assertIs(receive(saved, self.local, self.frame, packet, demo.TARGET), saved)
        self.assertTrue(retry["advanced_rejected"])
        self.assertEqual(retry["extra_saves"], 0)

    def test_terminal_explains_the_correction_and_the_lost_reply(self):
        self.assertEqual(output("--json"), canonical(self.data) + "\n")
        text = output()
        for phrase in (
            "Order 817",
            "conflict",
            "order 871",
            "shelf scan",
            "snapshot was refused",
            "added 0 saves",
        ):
            self.assertIn(phrase, text)
