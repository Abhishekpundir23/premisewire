"""Process exits at either side of the SQLite commit boundary."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_updates_demo import _history, _notes
from premisewire import WireError, canonical
from premisewire.observer import RunObserver, build_feed
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore

_WORKER = """
import json, os, sys
from premisewire import review_desk as module
from premisewire.review_desk import ReviewDesk

path,mode=sys.argv[1:]
payload=json.load(sys.stdin)
desk=ReviewDesk(path)
if mode=='prepare':
    original=module._save
    def fail_after_first(*args):
        original(*args)
        os._exit(71)
    module._save=fail_after_first
    desk.prepare(**payload)
else:
    if mode=='confirm':
        original=module._slot
        def stop_on_second(db,reviewer,case_id,key):
            if key==payload["shown"][1]["id"]:
                count=db.execute("SELECT COUNT(*) FROM review_displays WHERE confirmed=1").fetchone()[0]
                if count==1:
                    os._exit(72)
                raise RuntimeError("first row was not saved")
            return original(db,reviewer,case_id,key)
        module._slot=stop_on_second
    outcomes=desk.confirm(**payload)
    if mode=="reply" and all(r["outcome"]=="saved" for r in outcomes):
        os._exit(73)
raise RuntimeError("expected worker interruption")
"""


class DeskWorkers(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "queue #.db"
        TrackedTurnStore.create(self.path)
        self.host = dict(reviewer="mira", case_id="desk")
        self.observer = RunObserver(self.path)
        samples = _history()
        packet = build_feed(case_id="desk", samples=samples[:2])
        self.observer.apply(packet, case_id="desk", expected=packet["digest"])
        notes = [n | dict(version=1) for n in _notes(samples)]
        self.options = dict(**self.host, feed=packet, expected=packet["digest"], notes=notes)
        rows = ReviewDesk(self.path).prepare(**self.options)
        self.shown = [dict(id=row["id"], ticket=row["ticket"]) for row in rows[:2]]

    def stop(self, mode, payload, code):
        result = subprocess.run(
            [sys.executable, "-c", _WORKER, self.path, mode],
            input=canonical(payload),
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual((result.stdout, result.returncode), ("", code), result.stderr)

    def test_worker_dies_during_replacement(self):
        newer = [n | dict(instance="second", version=2) for n in self.options["notes"]]
        self.stop("prepare", self.options | dict(notes=newer), 71)
        fresh = ReviewDesk(self.path)
        self.assertEqual(
            [r["outcome"] for r in fresh.confirm(**self.host, shown=self.shown)], ["saved", "saved"]
        )
        self.assertEqual(
            [r["attention"] for r in fresh.prepare(**self.options)], ["open", "open", "new"]
        )

    def test_partial_write_dies_then_the_committed_reply_is_lost(self):
        head = self.observer.head(case_id="desk")
        request = dict(**self.host, shown=self.shown)
        self.stop("confirm", request, 72)
        self.assertEqual(
            [r["attention"] for r in ReviewDesk(self.path).prepare(**self.options)], ["new"] * 3
        )
        self.stop("reply", request, 73)
        fresh = ReviewDesk(self.path)
        self.assertEqual([r["outcome"] for r in fresh.confirm(**request)], ["duplicate"] * 2)
        self.assertEqual(
            [r["attention"] for r in fresh.prepare(**self.options)], ["open", "open", "new"]
        )
        self.assertEqual(self.observer.head(case_id="desk"), head)
        with self.assertRaises(WireError):
            fresh.confirm(case_id="desk", reviewer="dev", shown=self.shown)
