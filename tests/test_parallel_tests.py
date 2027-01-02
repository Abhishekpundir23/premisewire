"""Exercise the CI runner in tiny, independent checkouts."""

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent

RUNNER = Path(__file__).resolve().parents[1] / "tools" / "parallel_tests.py"


class ParallelTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        (self.root / "tests").mkdir()
        (self.root / "tools").mkdir()
        shutil.copyfile(RUNNER, self.root / "tools" / RUNNER.name)

    def module(self, name, source):
        (self.root / "tests" / f"test_{name}.py").write_text(dedent(source), encoding="utf8")

    def execute(self, success=False):
        result = subprocess.run(
            [sys.executable, "-m", "tools.parallel_tests"],
            cwd=self.root,
            env=dict(os.environ, PYTHONPATH="fixture_path"),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode == 0, success, result.stdout)
        if not success:
            self.assertNotIn("\nRan ", result.stdout)
        return result.stdout

    def test_whole_modules_share_fixtures_and_workers_have_separate_temporary_storage(self):
        for name in ("a", "b", "c"):
            self.module(
                name,
                """
                import json, os, sys, tempfile, unittest
                from pathlib import Path

                class Example(unittest.TestCase):
                    @classmethod
                    def setUpClass(cls):
                        with Path(__name__).open("x") as f:
                            json.dump([os.getpid(), tempfile.gettempdir()], f)

                    def test_environment(self):
                        self.assertEqual(os.environ["PYTHONPATH"], "fixture_path")

                    def test_root(self):
                        self.assertTrue(Path("tests").is_dir())
                """,
            )
        log = self.execute(success=True)
        self.assertEqual(log.count("\nRan "), 1)
        self.assertRegex(log, r"Ran 6 tests in [0-9]+\.[0-9]{3}s\nOK\n$")
        self.assertLess(log.index("test_c.Example"), log.index("Worker 1 ran 4 tests"))
        self.assertLess(log.index("test_b.Example"), log.index("Worker 2 ran 2 tests"))
        self.assertIn("Worker 2 ran 2 tests", log)
        a, b, c = (json.loads((self.root / f"test_{name}").read_text()) for name in "abc")
        self.assertEqual(a, c)
        self.assertNotEqual(a[0], b[0])
        self.assertNotEqual(a[1], b[1])
        self.assertFalse(Path(a[1]).exists())
        self.assertFalse(Path(b[1]).exists())

    def test_empty_discovery_and_import_errors_are_not_success(self):
        self.assertIn("Empty discovery", self.execute())
        self.module("broken", "raise RuntimeError('bad import')")
        self.assertIn("bad import", self.execute())

    def test_custom_suite_setup_cannot_be_silently_discarded(self):
        self.module(
            "suite",
            """
            import unittest
            class WithSetup(unittest.TestSuite):
                def run(self, result, debug=False):
                    raise RuntimeError("setup failed")

            class Example(unittest.TestCase):
                def test_case(self): pass

            def load_tests(loader, tests, pattern):
                return WithSetup(tests)
            """,
        )
        self.assertIn("Cannot split custom test suites", self.execute())

    def test_duplicate_ids_are_rejected(self):
        self.module(
            "duplicates",
            """
            import unittest
            class Example(unittest.TestCase):
                def test_example(self): pass
                def test_other(self): pass
                def id(self): return 'duplicate'
            """,
        )
        self.assertIn("duplicate test IDs", self.execute())

    def test_both_failure_and_skip_logs_survive(self):
        for name, command in (("a", "self.fail('bad answer')"), ("b", "self.skipTest('missing')")):
            self.module(
                name,
                f"""
                import unittest
                class Example(unittest.TestCase):
                    def test_check(self): {command}
                """,
            )
        log = self.execute()
        self.assertIn("AssertionError: bad answer", log)
        self.assertIn("skipped 'missing'", log)

    def test_a_case_that_silently_omits_itself_is_detected(self):
        self.module(
            "silent",
            """
            import unittest
            class Example(unittest.TestCase):
                def test_check(self): pass
                def run(self, result): return result
            """,
        )
        self.assertIn("coverage changed", self.execute())

    def test_a_worker_that_exits_zero_without_results_is_rejected(self):
        self.module(
            "interrupted",
            """
            import os, unittest
            class Example(unittest.TestCase):
                def test_interrupt(self): os._exit(0)
            """,
        )
        self.assertIn("Worker 1 failed", self.execute())

    def test_worker_discovery_drift_cannot_substitute_a_different_case(self):
        self.module(
            "drift",
            """
            import sys, unittest
            class Example(unittest.TestCase):
                if "--worker" in sys.argv:
                    def test_other(self): pass
                else:
                    def test_first(self): pass
            """,
        )
        log = self.execute()
        self.assertIn("test_other", log)
        self.assertIn("coverage changed", log)
