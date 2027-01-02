"""Run the installed-wheel CI suite in two isolated processes, checking every test ID."""

import json
import os
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory


def _cases(suite):
    if type(suite) is not unittest.TestSuite:
        raise RuntimeError("Cannot split custom test suites without losing their behavior")
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from _cases(test)
        else:
            yield test


def discover():
    loader = unittest.TestLoader()
    cases = list(_cases(loader.discover("tests")))
    if loader.errors:
        raise RuntimeError("\n".join(loader.errors))
    ids = [test.id() for test in cases]
    if not ids or len(set(ids)) != len(ids):
        raise RuntimeError("Empty discovery or duplicate test IDs")

    # Keep class and module fixtures together, preserving discovery order within a group.
    modules = sorted({type(test).__module__ for test in cases})
    owners = {name: i % 2 for i, name in enumerate(modules)}
    groups = [[] for _ in range(min(2, len(modules)))]
    for test in cases:
        groups[owners[type(test).__module__]].append(test)
    return groups


def manifest(groups):
    return [[test.id() for test in group] for group in groups]


class Results(unittest.TextTestResult):
    def __init__(self):
        super().__init__(unittest.TextTestRunner().stream, descriptions=True, verbosity=2)
        self.passed = []

    def addSuccess(self, test):
        self.passed.append(test.id())
        super().addSuccess(test)


def worker(index):
    groups = discover()
    report = dict(discovered=manifest(groups))
    suite = unittest.TestSuite(groups[index])
    result = Results()
    result.startTestRun()
    try:
        suite.run(result)
    finally:
        result.stopTestRun()
    result.printErrors()
    print(f"Worker {index + 1} ran {result.testsRun} tests")
    if not result.wasSuccessful() or result.skipped or result.testsRun != len(result.passed):
        return 1
    report["passed"] = result.passed
    Path(os.environ["TMPDIR"], "passed.json").write_text(json.dumps(report), encoding="utf8")
    return 0


def run_group(index):
    with TemporaryDirectory(prefix="pw") as tmp:
        with subprocess.Popen(
            [sys.executable, "-m", "tools.parallel_tests", "--worker", str(index)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=dict(os.environ, TMPDIR=tmp, TMP=tmp, TEMP=tmp),
        ) as process:
            for line in process.stdout:
                sys.stdout.buffer.write(line)
                sys.stdout.buffer.flush()
        path = Path(tmp, "passed.json")
        report = None
        if process.returncode == 0 and path.is_file():
            report = json.loads(path.read_text(encoding="utf8"))
        return report


def main():
    started = time.monotonic()
    expected = manifest(discover())
    valid = True
    with ThreadPoolExecutor(max_workers=2) as pool:
        for index, report in enumerate(pool.map(run_group, range(len(expected)))):
            if report != dict(discovered=expected, passed=expected[index]):
                print(f"Worker {index + 1} failed or test coverage changed.", file=sys.stderr)
                valid = False
    if not valid:
        return 1
    print(f"Ran {sum(map(len, expected))} tests in {time.monotonic() - started:.3f}s")
    print("OK")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] in (["--worker", "0"], ["--worker", "1"]):
        sys.exit(worker(int(sys.argv[2])))
    if len(sys.argv) != 1:
        sys.exit("Usage: python -m tools.parallel_tests")
    sys.exit(main())
