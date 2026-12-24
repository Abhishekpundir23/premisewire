"""Keep the full 40-case replay opt-in. Check one opening in both runtimes."""

import shutil
import unittest

from experiments.build_actions.__main__ import crosscheck
from experiments.build_actions.cases import cases


@unittest.skipUnless(shutil.which("node"), "requires Node.js 22+")
class BuildActionReplayTests(unittest.TestCase):
    def test_six_positions_of_the_same_correct_choice(self):
        result = crosscheck([next(cases())])
        self.assertEqual(
            result,
            dict(
                cases=1,
                verified=6,
                recommended=6,
                proposals=36,
                accepted=6,
                rejected=30,
                read_rejected=6,
                null_rejected=6,
                stale_rejected=6,
                menu_bytes=1800,
                decision_bytes=774,
                menu_digest="0b537f647454c75840db08a0867ea3dc7303c1c5866866f0ce5b36f50da76be8",
                decision_digest="675c57c1130a2b0ffba180eedaa9c3307cff43f0ed35e83c30e19b0f5e1c8a49",
            ),
        )
