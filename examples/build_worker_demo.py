"""Reopen a saved review from Node.js while a separate Python worker owns the journal."""

import argparse
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from selectors import EVENT_READ, DefaultSelector
from tempfile import TemporaryDirectory
from time import monotonic

from premisewire import canonical
from premisewire.protocol import decode

from .build_refresh_demo import create


def _ready(stream):
    # One deadline covers the whole line. Probing the socket would spend a request.
    deadline = monotonic() + 10
    pending = b"READY\n"
    with DefaultSelector() as selector:
        selector.register(stream, EVENT_READ)
        while pending:
            if not selector.select(max(0, deadline - monotonic())):
                raise TimeoutError("missing archive worker greeting")
            part = stream.read(len(pending))
            if not part or not pending.startswith(part):
                raise RuntimeError("local archive worker did not start")
            pending = pending[len(part) :]


@contextmanager
def _worker(root, channel, journal, requests):
    command = [
        sys.executable,
        "-m",
        "premisewire",
        "serve-build",
        "--left",
        root / "start.json",
        root / "unit.json",
        root / "final.json",
        "--right",
        root / "start.json",
        root / "final.json",
        "--expect",
        root / "context.json",
        "--explanation",
        root / "explanation.json",
        "--authority",
        root / "authority.json",
        "--journal",
        root / journal,
        "--channel",
        channel,
        "--requests",
        str(requests),
        "--timeout-ms",
        "10000",
    ]
    with subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0
    ) as worker:
        try:
            _ready(worker.stdout)
            yield
            out, err = worker.communicate(timeout=5)
            if worker.returncode or out or err or channel.exists():
                raise RuntimeError("local archive worker did not close cleanly")
        finally:
            if worker.poll() is None:
                worker.kill()
                worker.wait(timeout=5)


def _read(channel, authority, inputs, earlier=None):
    # The host gives the reader its own authority file and no worker file paths.
    (channel.parent / "reader.json").write_text(canonical(authority), encoding="utf-8")
    result = subprocess.run(
        ["node", Path(__file__).with_suffix(".mjs").resolve(), channel],
        cwd=channel.parent,
        input=canonical(dict(inputs, earlier=earlier)).encode(),
        capture_output=True,
        timeout=20,
    )
    if result.returncode or result.stderr:
        raise RuntimeError("the Node.js reader could not check the example")
    return decode(result.stdout)


def run():
    if os.name != "posix":
        raise RuntimeError("Use a POSIX system with Unix domain sockets for this demo")
    with TemporaryDirectory() as private, TemporaryDirectory(dir="/tmp") as local:
        root = Path(private) / "worker"
        channel = Path(local).resolve() / "review.sock"
        create(root, "corrected")

        def load(name):
            return decode((root / f"{name}.json").read_bytes())

        inputs = dict(
            previous=(root / "previous.json").read_bytes().decode(),
            explanation=(root / "explanation.json").read_bytes().decode(),
            left=[load(name) for name in ("start", "unit", "final")],
            expected=load("context"),
            bookmark=load("bookmark"),
        )
        corrected = load("authority")
        original = dict(corrected, generation=1, permission=load("permission"), grant=load("grant"))
        withdrawn = dict(corrected, generation=3, permission=None, grant=None)

        def publish(state):
            (root / "authority.json").write_text(canonical(state), encoding="utf-8")

        # Change revisions only between worker lifetimes in this simulation.
        publish(original)
        with _worker(root, channel, "release.sqlite", 2):
            before = _read(channel, original, inputs)
        publish(corrected)
        with _worker(root, channel, "active.sqlite", 3):
            after = _read(channel, corrected, inputs, before["packet"])
        offline = _read(channel, corrected, inputs)
        publish(withdrawn)
        denied = _read(channel, withdrawn, inputs)
        result = dict(
            original=before["review"],
            corrected=after["review"],
            old_rejected=after["old_rejected"],
            offline=offline["review"],
            withdrawn=denied["review"],
        )
        if result != dict(
            original=dict(status="current", evidence="same", requests=2),
            corrected=dict(status="replaced", evidence="different", requests=3),
            old_rejected=True,
            offline=dict(status="unavailable", evidence=None, requests=1),
            withdrawn=dict(status="withdrawn", evidence=None, requests=0),
        ):
            raise RuntimeError("unexpected archive review")
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--json", action="store_true", help="show the checked findings and request counts"
    )
    args = parser.parse_args()
    result = run()
    if args.json:
        print(canonical(result))
        return
    print("Both workers first reported saving Unit before Build.")
    print("The corrected journal shows a joint save. The histories differ.")
    print("The reader rejected the earlier reply.")
    print("With the worker offline, the reader withheld the finding.")
    print("After withdrawal, the reader made no request.")


if __name__ == "__main__":
    main()
