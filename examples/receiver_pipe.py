"""A Python producer withdraws a report while a Node.js reader awaits confirmation.

The host simulates authenticated pipes on one machine. Each Node process
starts in its own desk's directory. Only exchange messages cross the pipes.
"""

import os
import subprocess
from pathlib import Path
from selectors import EVENT_READ, DefaultSelector
from tempfile import TemporaryDirectory
from time import monotonic

from premisewire import canonical
from premisewire.review_exchange import MAX_MESSAGE, ReviewExchange, verify_exchange_receipt
from premisewire.review_outbox import ReviewOutbox

from .review_tool_demo import _change, _write_case

_NODE = ["node", "--no-warnings", Path(__file__).resolve().with_suffix(".mjs")]
_REQUEST = "report-7"
_ROUTE = dict(recipient="release", task="job-7", case_id="reviewtool", reviewer="mira")


def _frame(packet):
    return canonical(packet).encode() + b"\n"


def _probe(stream):
    # A worker that exits early or sends only part of a line must fail the demo.
    deadline = monotonic() + 20
    with DefaultSelector() as selector:
        selector.register(stream, EVENT_READ)
        data = b""
        while len(data) <= MAX_MESSAGE:
            if not selector.select(max(0, deadline - monotonic())):
                raise TimeoutError("missing review probe")
            part = os.read(stream.fileno(), MAX_MESSAGE + 1 - len(data))
            if not part:
                break
            data += part
            if data.endswith(b"\n"):
                return data[:-1]
    raise ValueError("missing or oversized review probe")


def _live(root, confirm, *, offer=None, encoding="a2a", interrupt=None):
    operation = "accept" if offer is not None else "read"
    with subprocess.Popen(
        [*_NODE, operation, encoding],
        cwd=root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as child:
        try:
            if offer is not None:
                child.stdin.write(_frame(offer))
                child.stdin.flush()
            reply = confirm(_probe(child.stdout))
            if interrupt is not None:
                interrupt()
            data, err = child.communicate(_frame(reply), timeout=20)
            if err or (operation == "read" and data):
                raise ValueError("unexpected Node worker output")
            if operation == "read" and child.returncode == 2:
                return None
            if child.returncode:
                raise ValueError("Node worker failed")
            return data
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)


def _control(root, operation, data=b""):
    return subprocess.run(
        [*_NODE, operation], cwd=root, input=data, capture_output=True, timeout=20, check=True
    ).stdout


def run(encoding="a2a"):
    if os.name != "posix":
        raise RuntimeError("Use POSIX pipes for this demo")
    with TemporaryDirectory() as tmp:
        desk = Path(tmp) / "Node desk"
        _write_case(desk, "mira")
        host, notes = _write_case(Path(tmp) / "Python producer", "mira")
        source = ReviewExchange(host["database"], sender="build", **_ROUTE)
        box = ReviewOutbox(host["database"], sender="build")
        inputs = {k: host[k] for k in ("feed", "pending", "packets", "expected")}
        inputs["slots"] = [
            dict(id="brief", field="status"),
            dict(id="audit", field="receipt_current"),
        ]

        def confirm(probe):
            return source.confirm(_REQUEST, probe, **inputs)

        offer = box.issue(_REQUEST, **_ROUTE, encoding=encoding, **inputs)
        receipt = _live(desk, confirm, offer=offer, encoding=encoding)
        verify_exchange_receipt(offer, receipt, encoding=encoding)
        if _live(desk, confirm) is None:
            raise ValueError("initial report should have opened")

        def withdraw(job):
            target = dict(_ROUTE, request=_REQUEST, sender="build")
            if any(job[k] != value for k, value in target.items()):
                raise ValueError("unknown withdrawal route")
            return _control(desk, "withdraw", _frame(job["notice"]))

        def interrupt():
            # A separate control worker can retire the offer while the original
            # worker waits for a confirmation prepared before this revocation.
            _change("revoke", host, notes)
            (job,) = box.pending()
            withdraw(job)  # lose this acknowledgement

        if _live(desk, confirm, interrupt=interrupt) is not None:
            raise ValueError("a withdrawal should have stopped the pending read")

        # The restarted sender knows which withdrawal needs another attempt.
        restarted = ReviewOutbox(host["database"], sender="build")
        (retry,) = restarted.pending()
        reply = withdraw(retry)
        recorded = restarted.acknowledge(retry["sequence"], reply, recipient="release")
        if not recorded or restarted.pending():
            raise ValueError("withdrawal unresolved")
        if _control(desk, "receipt") != receipt:
            raise ValueError("lost the historical receipt")
        return dict(
            encoding=encoding,
            initial_read_verified=True,
            interrupted_read_withheld=True,
            withdrawal_retry_acknowledged=True,
            historical_receipt_preserved=True,
        )


if __name__ == "__main__":
    print(canonical(run()))
