"""Read both wire encodings and change strategy after each delivery in Node.js."""

import shutil
import unittest

from experiments.watch_batch.peers import compare
from experiments.watch_batch.routes import SCHEDULES


@unittest.skipUnless(shutil.which("node"), "requires Node.js 22 or later")
class BatchPeers(unittest.TestCase):
    def test_automatic_choice_and_continuation_after_switch(self):
        result = compare()
        self.assertEqual(result["verified"], [spec.name for spec in SCHEDULES])
        self.assertEqual(len(result["verified"]), 18)
