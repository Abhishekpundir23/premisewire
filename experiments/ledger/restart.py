"""Stop real receiver processes on either side of COMMIT in a temporary ledger.

These tests cover process loss on one machine. Disk and power failures remain untested.
Node sends normal table stamps. Only the Python receiver sees the subscriptions.
"""

import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire
from premisewire import WireError, canonical
from premisewire.ledger import ReviewLedger
from premisewire.protocol import decode

from .scenarios import histories

# The abrupt exit and private commit hook exist only in this isolated worker.
# Its cwd is a fresh temporary directory shared with the recovering receiver.
_WORKER = """
import os, sys
sys.path.insert(0, sys.argv[1])
from premisewire import ledger
from premisewire.protocol import decode

job = decode(sys.stdin.buffer.read())
commit = ledger._commit

def interrupt(db):
    if not db.in_transaction or db.total_changes != 1:
        raise RuntimeError("expected a single uncommitted ledger write")
    if job["phase"] == "before":
        os._exit(71)
    commit(db)
    if not db.in_transaction and job["phase"] == "after":
        os._exit(72)
    raise RuntimeError("missed the commit boundary")

ledger._commit = interrupt
receiver = ledger.ReviewLedger("notes.sqlite3")
inputs = (lambda: job["host"], lambda: job["feed"],
          lambda pin: job["files"][pin].encode("ascii"),
          lambda: bytes.fromhex(job["stamp"]))
if job["ack"]:
    receiver.acknowledge(*job["ack"], *inputs)
else:
    receiver.advance(*inputs)
"""


def node_stamps(offers, tables):
    files = {pin: raw.decode("ascii") for pin, raw in tables.items()}
    peer = Path(__file__).with_name("peer.mjs")
    proc = subprocess.run(
        ["node", str(peer)],
        input=canonical(dict(files=files, offers=offers)).encode(),
        stdout=subprocess.PIPE,
        check=True,
        timeout=90,
    )
    stamps = [bytes.fromhex(value) for value in decode(proc.stdout)]
    if len(stamps) != len(offers) or any(len(value) != 32 for value in stamps):
        raise ValueError("missing table stamps")
    return stamps


def _recover(directory, step, phase, ack=()):
    pin = step.host["approval"]["table"]["artifact"]
    job = dict(
        phase=phase,
        host=step.host,
        feed=step.feed,
        files={pin: step.tables[pin].decode("ascii")},
        stamp=step.stamp.hex(),
        ack=list(ack),
    )
    # Use the exact parent library even from an isolated offline wheel replay.
    library = Path(premisewire.__file__).resolve().parents[1]
    child = subprocess.run(
        [sys.executable, "-BIS", "-c", _WORKER, str(library)],
        cwd=directory,
        input=canonical(job).encode(),
        stdout=subprocess.PIPE,
        timeout=30,
    )
    if child.returncode != {"before": 71, "after": 72}[phase] or child.stdout:
        raise RuntimeError("worker did not stop silently at the selected commit boundary")

    receiver = ReviewLedger(directory / "notes.sqlite3")
    operation = receiver.acknowledge if ack else receiver.advance
    inputs = step.args()
    # The first recovery loses access after calculating its tentative report.
    grants = iter([step.host] * 5 + [{"grant": "none"}])
    denied = operation(*ack, grants.__next__, *inputs[1:])
    if denied != {"action": "deny"} or next(grants, None) is not None:
        raise ValueError("recovery failed to honor withdrawal before commit")
    reply = operation(*ack, *inputs)
    if operation(*ack, *inputs) != dict(reply, action="duplicate"):
        raise ValueError("repeated recovery changed the ledger")
    if receiver.pending(*inputs) != dict(reply, action="pending"):
        raise ValueError("recovered report differs from durable state")
    return reply


def _note(reply, name):
    return next(row for row in reply["pending"] if row["id"] == name)


def replay():
    steps = next(h for h in histories() if h.key == "b1-recovered1").steps
    offers = [dict(approval=s.host["approval"], feed=s.feed) for s in steps]
    stamps = node_stamps(offers, steps[0].tables)
    if stamps != [s.stamp for s in steps]:
        raise ValueError("Node and Python issued different approvals")
    steps = [replace(s, stamp=stamp) for s, stamp in zip(steps, stamps, strict=True)]
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        receiver = ReviewLedger(directory / "notes.sqlite3")
        start = receiver.enroll(*steps[0].args())
        if start["action"] != "enrolled" or start["pending"]:
            raise ValueError("expected an empty enrollment")
        first = _recover(directory, steps[1], "before")
        second = _recover(directory, steps[2], "after")
        advances = [first["action"], second["action"]]
        if advances != ["advanced", "duplicate"]:
            raise ValueError("unexpected recovery of an interrupted advance")

        # Epoch three has the same answers but invalidates epoch two's tickets.
        args = steps[2].args()
        try:
            receiver.acknowledge("release", _note(first, "release")["ticket"], *args)
        except WireError as error:
            if str(error) != "stale or mismatched review acknowledgment":
                raise
        else:
            raise ValueError("accepted an expired release ticket")
        if receiver.pending(*args) != dict(second, action="pending"):
            raise ValueError("expired acknowledgment changed the ledger")

        # The release answer returns to its baseline and then changes again.
        fourth = receiver.advance(*steps[3].args())
        fifth = receiver.advance(*steps[4].args())
        release = _note(fifth, "release")
        if (
            _note(fourth, "release")["changes"][0]["current"] != "supported"
            or (release["first_epoch"], release["last_epoch"], release["updates"]) != (2, 5, 3)
            or release["changes"][0]
            != dict(
                goal="release.approved",
                baseline="supported",
                current="conflict",
                observed=["conflict", "supported"],
            )
        ):
            raise ValueError("lost or double-counted a release correction")

        acknowledgments = []
        remaining = fifth["pending"]
        for phase, name in (("before", "release"), ("after", "recovery")):
            ticket = _note(fifth, name)["ticket"]
            reply = _recover(directory, steps[4], phase, (name, ticket))
            remaining = [row for row in remaining if row["id"] != name]
            if reply["pending"] != remaining:
                raise ValueError("acknowledgment affected unrelated notes")
            acknowledgments.append(reply["action"])
        if acknowledgments != ["acknowledged", "duplicate"]:
            raise ValueError("unexpected recovery of an interrupted acknowledgment")
        return dict(
            node_stamps=len(stamps),
            process_exits=len(advances) + len(acknowledgments),
            recovery_denials=len(advances) + len(acknowledgments),
            stale_rejections=1,
            advance_retries=advances,
            ack_retries=acknowledgments,
            pending_after_recovery=[row["id"] for row in remaining],
        )


if __name__ == "__main__":
    print(canonical(replay()))
