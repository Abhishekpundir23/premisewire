"""Withdraw a review from two desks and retry only the lost acknowledgement.

Each CLI call starts a fresh process. This host simulates authenticated local
channels and keeps a separate review database and files for each participant.
"""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import canonical
from premisewire.protocol import decode

from .exchange_pipe import _peer, _relay, _run
from .review_tool_demo import _change


def _outbox(*args, data=b""):
    return subprocess.run(
        [sys.executable, "-m", "premisewire", "outbox", *args],
        input=data,
        capture_output=True,
        check=True,
        timeout=20,
    ).stdout


def _to(args, name):
    # The desks share a task and request ID but have different authenticated routes.
    route = args.copy()
    route[route.index("--recipient") + 1] = name
    return route


def run():
    if os.name != "posix":
        raise RuntimeError("Use POSIX pipes for this demo")
    with TemporaryDirectory() as directory:
        root = Path(directory)
        host, notes, _, source = _peer(root / "build")
        sender = [host["database"], "--sender", "build"]
        routes, readers, receipts = {}, {}, {}
        for name in ("east", "west"):
            _, _, route, consumer = _peer(root / name)
            routes[name] = _to(route, name)
            readers[name] = _to(consumer, name)
            producer = _to(source, name)
            offer = root / name / "received"
            offer.write_bytes(_outbox("issue", *producer))
            receipts[name] = _relay(["accept", *readers[name], "--offer", offer], producer)

        attempts = []

        def send(item, *, lose_reply=False):
            name = item["recipient"]
            attempts.append(name)
            # Only the notice travels to this peer. Its route is provisioned locally.
            reply = _run(
                "withdraw", *routes[name], "--notice", "-", data=canonical(item["notice"]).encode()
            )
            if lose_reply:
                return
            result = _outbox(
                "acknowledge",
                *sender,
                "--recipient",
                name,
                "--sequence",
                str(item["sequence"]),
                "--receipt",
                "-",
                data=reply,
            )
            if decode(result) is not True:
                raise ValueError("expected a new withdrawal acknowledgement")

        def interrupt():
            # A confirmation is already in flight to East. Revoke access and
            # let a new worker discover both withdrawals from the database alone.
            _change("revoke", host, notes)
            first, second = decode(_outbox("pending", *sender))
            send(first, lose_reply=True)
            send(second)
            (retry,) = decode(_outbox("pending", *sender))
            if retry != first:
                raise ValueError("expected only the missing acknowledgement")
            send(retry)

        withheld = _relay(["read", *readers["east"]], _to(source, "east"), interrupt) is None
        return dict(
            withdrawal_attempts=attempts,
            interrupted_read_withheld=withheld,
            remaining=decode(_outbox("pending", *sender)),
            receipts_preserved=all(
                _run("receipt", *route) == receipts[name] for name, route in routes.items()
            ),
        )


if __name__ == "__main__":
    print(canonical(run()))
