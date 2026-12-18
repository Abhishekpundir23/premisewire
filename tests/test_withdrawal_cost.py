"""Check both methods of querying the application outbox, without timing assertions."""

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.withdrawals.cost import _trial


class WithdrawalCostTest(unittest.TestCase):
    def test_ready_set_with_several_densities(self):
        # Only the optional set-based query requires SQLite's JSON functions.
        with closing(sqlite3.connect(":memory:")) as db:
            try:
                db.execute("SELECT value FROM json_each('[1]')").fetchall()
            except sqlite3.OperationalError:
                self.skipTest("SQLite JSON functions unavailable")
        for affected in (4, 8):
            for method in ("app", "outbox"):
                with TemporaryDirectory() as folder:
                    result = _trial(Path(folder), 8, method, affected=affected, repeats=1)
                expected = {"app", "sql"} if method == "app" else {"outbox"}
                self.assertEqual(set(result["idle_ns"]), expected)
                self.assertEqual(set(result["ready_ns"]), expected)
                self.assertEqual(result["affected"], affected)
