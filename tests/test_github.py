import unittest

from premisewire import WireError, evaluate, parse, policy_id
from premisewire.github import from_run


class ActionsTest(unittest.TestCase):
    def setUp(self):
        self.sha = "b" * 40
        self.run = {
            "databaseId": 88,
            "headSha": self.sha,
            "attempt": 1,
            "jobs": [
                {"name": name, "databaseId": i, "status": "completed", "conclusion": "success"}
                for i, name in enumerate(["lint", "unit"], 1)
            ],
        }
        self.required = ["unit", "lint"]

    def state(self):
        p, e = parse(from_run(self.run, self.sha, self.required))
        return policy_id(p), evaluate(p, e, "checks.pass")["status"]

    def test_strict(self):
        pid, verdict = self.state()
        self.assertEqual(verdict, "supported")
        self.required.reverse()
        self.assertEqual(self.state()[0], pid)
        job = self.run["jobs"][0]
        for state in ("cancelled", "neutral", "skipped", "action_required", None):
            job["conclusion"] = state
            self.assertEqual(self.state(), (pid, "unknown"))
        job["conclusion"] = "failure"
        self.assertEqual(self.state(), (pid, "refuted"))
        self.run["jobs"].pop(0)
        self.assertEqual(self.state(), (pid, "unknown"))
        self.run["attempt"] = 2
        self.assertNotEqual(self.state()[0], pid)

    def test_mismatch(self):
        self.run["jobs"].append(self.run["jobs"][0])
        with self.assertRaises(WireError):
            self.state()
        self.run["jobs"].pop()
        self.run["headSha"] = "c" * 40
        with self.assertRaises(WireError):
            self.state()
