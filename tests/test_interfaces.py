import http.client
import json
import subprocess
import sys
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import digest, load_packet, parse, render
from premisewire.studio import Handler


class InterfaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join()

    def request(self, path, obj=None, headers=None, code=200):
        client = http.client.HTTPConnection(*self.httpd.server_address, timeout=4)
        self.addCleanup(client.close)
        client.request(
            "POST" if obj is not None else "GET",
            path,
            None if obj is None else json.dumps(obj),
            headers or {"Content-Type": "application/json"},
        )
        resp = client.getresponse()
        body = resp.read()
        self.assertEqual(resp.status, code, body[:200])
        self.assertEqual(resp.getheader("Cache-Control"), "no-store")
        return (
            json.loads(body)
            if resp.getheader("Content-Type").startswith("application/json")
            else body
        )

    def test_browser_assets(self):
        for path in ("/", "/studio.css", "/studio.js"):
            self.assertGreater(len(self.request(path)), 1000)

    def test_local_replay(self):
        for case in self.request("/api/examples")["examples"]:
            payload = {key: case[key] for key in ("source", "goal", "step")}
            state = self.request("/api/evaluate", payload)
            policy, events = parse(case["source"])
            subset = load_packet(policy, [], state["envelope"])
            self.assertEqual(state["digest"], digest(policy, subset))
            self.assertEqual(state["digest"], digest(policy, events[: case["step"]]))
            self.assertEqual(len(state["events"]), len(events))
            self.assertEqual(len(subset), case["step"])
            self.request("/api/evaluate", payload | {"step": True}, code=400)
            self.request("/api/evaluate", payload | {"step": len(events) + 1}, code=400)
            self.request("/api/evaluate", payload | {"source": "oops"}, code=400)
            self.request("/api/evaluate", payload | {"goal": "bad"}, code=400)
            self.request("/api/evaluate", payload, {"Origin": "https://example.org"}, 403)
            self.request("/api/evaluate", payload, {"Content-Type": "text/plain"}, 415)
        self.request("/absent", code=404)

    def test_cli(self):
        def cli(*args, code=0):
            run = subprocess.run(
                [sys.executable, "-m", "premisewire", *args],
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(run.returncode, code, run.stderr)
            if code == 2:
                self.assertNotIn("Traceback", run.stderr)
            return run.stdout

        with TemporaryDirectory() as directory:
            doc, save, base, change, old = [
                Path(directory) / s for s in ("demo.pw", "receipt", "base", "delta", "old.pw")
            ]
            doc.write_text(cli("example"), encoding="utf8")
            p, e = parse(doc.read_text())
            old.write_text(render(p, e[:3]))
            goal = "release.ready"
            self.assertEqual(json.loads(cli("check", doc))["events"], 7)
            self.assertEqual(json.loads(cli("ask", doc, goal, "--step", "4"))["status"], "unknown")
            save.write_text(cli("receipt", old, goal))
            self.assertTrue(json.loads(cli("verify", doc, goal, save, "--step", "5"))["current"])
            self.assertFalse(json.loads(cli("verify", doc, goal, save, code=1))["current"])
            base.write_text(cli("cursor", old))
            change.write_text(cli("send", doc, "--since", base))
            cli("merge", old, change, "--writer", "qa", code=2)
            new = cli("merge", old, change, "--writer", "qa", "--writer", "reviewer")
            self.assertEqual(digest(*parse(new)), digest(p, e))
            cli("ask", doc, goal, "--step", "-1", code=2)
