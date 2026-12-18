"""Run independent review CLIs and relay one authenticated conversation locally.

The parent stands in for a trusted transport. Only the offer, probe, confirmation,
receipt and optional control messages travel between the two processes.
"""

import os
import subprocess
import sys
from pathlib import Path
from selectors import EVENT_READ, DefaultSelector
from tempfile import TemporaryDirectory

from premisewire import canonical
from premisewire.protocol import decode

from .review_tool_demo import _change, _write_case

_CLI = [sys.executable, "-m", "premisewire", "exchange"]
_SLOTS = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]


def _peer(root):
    host, notes = _write_case(root, "mira")
    (root / "slots").write_text(canonical(_SLOTS))
    route = [
        host["database"],
        "--case",
        "reviewtool",
        "--reviewer",
        "mira",
        "--sender",
        "build",
        "--recipient",
        "desk",
        "--task",
        "job-7",
        "--request",
        "report-7",
    ]
    live = [*route, "--expected", host["expected"], "--slots", root / "slots"]
    for key in ("feed", "pending", "packets"):
        live.extend(["--" + key, host[key]])
    return host, notes, route, live


def _run(*args, data=b""):
    return subprocess.run(
        [*_CLI, *args], input=data, capture_output=True, timeout=20, check=True
    ).stdout


def _relay(args, producer, before_return=None):
    # No shell, shared review paths or user-supplied executable. The receipt
    # recovery command below has no live step and uses _run instead.
    with subprocess.Popen(
        [*_CLI, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as child:
        try:
            with DefaultSelector() as selector:
                selector.register(child.stdout, EVENT_READ)
                if not selector.select(timeout=20):
                    raise TimeoutError("missing confirmation probe")
            probe = child.stdout.readline(4097)
            if decode(probe)["format"] != "premisewire/review-probe/1":
                raise ValueError("unexpected producer request")
            reply = _run("confirm", *producer, "--probe", "-", data=probe)
            if before_return is not None:
                before_return()
            stdout, stderr = child.communicate(reply, timeout=20)
            if before_return is not None:
                if child.returncode != 2 or stdout or b"Review exchange unavailable." not in stderr:
                    raise ValueError("expected a withheld report")
                return None
            if child.returncode or stderr:
                raise ValueError("unexpected receiver failure")
            return stdout
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()


def run(encoding="a2a"):
    if os.name != "posix":
        raise RuntimeError("Use POSIX pipes for this demo")
    with TemporaryDirectory() as directory:
        root = Path(directory)
        host, notes, sender, producer = _peer(root / "producer")
        _, _, route, consumer = _peer(root / "recipient")
        original = root / "producer" / "issued"
        message = root / "recipient" / "received"
        mode = ["--encoding", encoding]
        wire = _run("offer", *producer, *mode)
        original.write_bytes(wire)
        message.write_bytes(wire)
        accept = ["accept", *consumer, "--offer", message, *mode]
        _relay(accept, producer)  # producer never receives the first receipt
        receipt = _run(*accept)  # no remote call on an exact retry
        matched = _run("verify", "--offer", original, *mode, "--receipt", "-", data=receipt)
        if decode(matched) is not True:
            raise ValueError("lost receipt")
        read = ["read", *consumer]
        current = decode(_relay(read, producer))

        def interrupt():
            # A correction is delivered over a second trusted channel while
            # the old reply is in flight. The recipient has not seen the reply yet.
            _change("revoke", host, notes)
            notice = _run("notice", "--offer", original, *mode)
            closed = _run("withdraw", *route, "--notice", "-", data=notice)
            checked = _run(
                "verify-withdrawal",
                *sender,
                "--offer",
                original,
                *mode,
                "--receipt",
                "-",
                data=closed,
            )
            if decode(checked) is not True:
                raise ValueError("withdrawal did not match")

        withheld = _relay(read, producer, before_return=interrupt) is None
        if _run("receipt", *route) != receipt:
            raise ValueError("lost historical receipt")
        return dict(
            encoding=encoding,
            offer_bytes=len(wire.rstrip(b"\n")),
            receipt_recovered=True,
            before_correction=current,
            interrupted_read_withheld=withheld,
            historical_receipt_preserved=True,
        )


if __name__ == "__main__":
    print(canonical(run()))
