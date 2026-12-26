"""Check independent eligibility decisions and byte-for-byte correction replay."""

import shutil
import subprocess
import unittest
from collections import Counter

from experiments.correction_targets import __main__ as study
from experiments.correction_targets.language import trials


def _supported():
    node = shutil.which("node")
    if not node:
        return False
    version = subprocess.check_output([node, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


class CorrectionTargetInterop(unittest.TestCase):
    @unittest.skipUnless(_supported(), "Node.js 22+ required for correction replay")
    def test_cross_runtime_agreement(self):
        self.assertEqual(
            study.study(),
            dict(
                cases=60,
                proposals=376,
                accepted=211,
                rejected=165,
                blocked=dict(foreign=73, missing=60, retraction=16, withdrawn=16),
                stale_rejections_per_runtime=633,
            ),
        )

    def test_disagreement_and_noncanonical_bytes_stop_replay(self):
        t = trials()[0]
        proposals = study.conversation(t, Counter())["proposals"]
        packets = [p["packet"] for p in proposals]
        accepted = next(i for i, packet in enumerate(packets) if packet is not None)
        rejected = packets.index(None)
        for index, replacement in (
            (accepted, None),
            (accepted, packets[accepted] + "\n"),
            (rejected, packets[accepted]),
        ):
            responses = packets.copy()
            responses[index] = replacement
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "peer decision"):
                study.replay(t, proposals, responses)
        with self.assertRaises(ValueError):
            study.replay(t, proposals, packets[:-1])
