import os
import unittest

from experiments.delivery.contention import run


@unittest.skipUnless(os.name == "posix", "local POSIX checkpoints")
class Contention(unittest.TestCase):
    def test_writer_order_and_visibility(self):
        results = run()
        for key, writer, arrivals in (("delivery", "committed", 0), ("outbox", "busy", 1)):
            self.assertEqual(
                results[key],
                [
                    dict(change=name, writer=writer, arrivals=arrivals, readable=False)
                    for name in ("revoke", "confirm", "publish")
                ],
            )
