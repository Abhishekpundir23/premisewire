"""Local adapters. Keep recipient files and host configuration off the producer API."""

import os
import subprocess
from pathlib import Path
from selectors import EVENT_READ, DefaultSelector
from time import monotonic

from premisewire import WireError, canonical
from premisewire.protocol import _hash, decode
from premisewire.review_exchange import ReviewExchange

REQUEST = "report-7"
ROUTE = dict(sender="build", recipient="release", task="job-7")
SLOTS = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]


def inputs(host):
    return dict(slots=SLOTS, **{k: host[k] for k in ("feed", "pending", "packets", "expected")})


def desk(host, **changes):
    return ReviewExchange(
        **{k: host[k] for k in ("database", "reviewer", "case_id")}, **(ROUTE | changes)
    )


class Python:
    def __init__(self, host):
        self.host = host
        self.restart()

    def restart(self):
        self.receiver = desk(self.host)

    def close(self):
        pass

    def call(self, op, wire=None, *, confirm=None, encoding=None):
        if op in ("withdraw", "wrong_task"):
            target = desk(self.host, task="other") if op == "wrong_task" else self.receiver
            return target.withdraw(REQUEST, wire)

        def probe(message):
            if confirm is None:
                raise ValueError("unexpected probe")
            try:
                return confirm(message)
            except (WireError, OSError, EOFError) as exc:
                # ReviewExchange treats these as ordinary transport failures.
                # A driver failure must abort the study, even in a refusal case.
                raise RuntimeError("failed confirmation driver") from exc

        try:
            if op == "accept":
                return self.receiver.accept(
                    REQUEST, wire, confirm=probe, encoding=encoding, **inputs(self.host)
                )
            if op == "read":
                return _hash(self.receiver.read(REQUEST, confirm=probe, **inputs(self.host)))
            if op == "receipt":
                return self.receiver.receipt(REQUEST)
            raise ValueError("unknown operation")
        except WireError:
            return None


class Node:
    def __init__(self, host):
        self.root = host["database"].parent
        local = {k: v.name if isinstance(v, Path) else v for k, v in host.items()}
        local["caseId"] = local.pop("case_id")
        config = canonical(dict(host=local | ROUTE, request=REQUEST, slots=SLOTS))
        (self.root / "host.json").write_bytes(config.encode())
        self.child = None
        self.restart()

    def restart(self):
        self.close()
        self.child = subprocess.Popen(
            ["node", "--no-warnings", Path(__file__).resolve().with_name("worker.mjs")],
            cwd=self.root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )

    def close(self):
        if self.child is None:
            return
        with self.child as child:
            self.child = None
            child.stdin.close()
            try:
                if child.wait(timeout=5):
                    raise RuntimeError("recipient process failed")
            finally:
                if child.poll() is None:
                    child.kill()

    def _send(self, op, wire, encoding=None):
        self.child.stdin.write((canonical([op, wire, encoding]) + "\n").encode())
        self.child.stdin.flush()

    def _receive(self):
        # One frame per request. Neither an exit nor a silent worker counts as a refusal.
        pipe = self.child.stdout
        frame = b""
        deadline = monotonic() + 20
        with DefaultSelector() as events:
            events.register(pipe, EVENT_READ)
            while not frame.endswith(b"\n"):
                if not events.select(deadline - monotonic()):
                    raise TimeoutError("missing recipient response")
                raw = os.read(pipe.fileno(), 8192)
                if not raw or len(frame) + len(raw) > 8192:
                    raise ValueError("invalid recipient response")
                frame += raw
        return decode(frame)

    def call(self, op, wire=None, *, confirm=None, encoding=None):
        self._send(op, wire, encoding)
        kind, value = self._receive()
        if kind == "probe":
            if not confirm:
                raise ValueError("unexpected probe")
            self._send("reply", confirm(value))
            kind, value = self._receive()
        if kind == "held" and value is None:
            return None
        if kind != "result" or value is None:
            raise ValueError("unexpected recipient result")
        return value
