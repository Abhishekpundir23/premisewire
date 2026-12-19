"""Compile fixed labels without using a model or inferring an arrival order."""

from pathlib import Path

from premisewire import make_event, parse
from premisewire.protocol import decode

from ..transfer.checkers import conventional

CORPUS = Path(__file__).resolve().parents[1] / "transfer" / "cases.json"


def _compile(policy, reports):
    events, assertions = [], {}
    for row in reports:
        label = row["gold"]
        if label == "unclear":
            continue
        writer = row["id"].split(":")[0]
        if label == "withdraw":
            # A skipped report occupies no slot on the writer's event chain.
            kind, value = "retract", assertions[row["ref"]]
        elif label in ("yes", "no"):
            kind, value = "assert", ("!" if label == "no" else "") + row["atom"]
        else:
            raise ValueError("unrecognized reading")
        event = make_event(policy, events, writer, kind, value, row["text"])
        events.append(event)
        if kind == "assert":
            assertions[row["id"]] = event.id
    return tuple(events)


def cases():
    for group in decode(CORPUS.read_bytes()):
        policy, start = parse(group["policy"])
        if start:
            raise ValueError("expected an empty policy")
        goal = group["goal"]
        for case in group["cases"]:
            rows = case["reports"]
            status = conventional(policy, rows, [r["gold"] for r in rows], goal)
            if status != case["expected"]:
                raise ValueError("transfer answer key mismatch")
            yield case["id"], policy, _compile(policy, rows), goal, status


def stress_case():
    """Four independent senders, each with four ordered messages."""
    goal = "meeting.ready"
    policy = next(policy for _, policy, _, name, _ in cases() if name == goal)
    events = []
    for writer, literal in (
        ("calendar", "!slot.busy"),
        ("desk", "room.fits"),
        ("host", "host.confirmed"),
        ("venue", "room.closed"),
    ):
        for i in range(1, 5):
            if i == 2 or (writer == "venue" and i == 4):
                kind, value = "retract", events[-1].id
            else:
                kind, value = "assert", literal
            event = make_event(policy, events, writer, kind, value, f"Fixture {writer}:{i}")
            events.append(event)
    return "repeated", policy, tuple(events), goal, "supported"
