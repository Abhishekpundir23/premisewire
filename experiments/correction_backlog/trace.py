"""One intended arrival per conversation with a host action independent of the packet."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from random import Random
from time import sleep

import premisewire as pw

from ..correction_contention.workload import entries
from ..correction_frames.study import Flow, flows
from ..journal.schedules import require

CALLERS = ("atlas", "birch", "cedar", "delta")
METHODS = ("direct", "scripted", "receiver")
PROFILES = ("paced", "burst")


@dataclass(frozen=True)
class Offer:
    caller: str
    key: str
    due: int
    delay: bool
    flow: Flow

    @property
    def packet(self):
        return self.flow.messages[-1].envelope

    def action(self):
        t, item = self.flow.case, self.flow.messages[-1]
        slow = self.delay

        def latest():
            nonlocal slow
            if slow:
                slow = False
                sleep(0.008)
            return t.grant(t.before)

        return pw.CorrectionAction(
            t.before,
            t.request,
            item.choice,
            conversation=item.name,
            stage=item.stage,
            writer=t.writer,
            latest=latest,
        )


def trace(profile, number, short=False):
    require(profile in PROFILES, "unknown profile")
    cases = list(flows())
    require(len(cases) == 216, "changed frame study")
    Random(800000 + number).shuffle(cases)
    result = []
    for i, flow in enumerate(cases[:12] if short else cases):
        group, slot = divmod(i, 36)
        if profile == "paced":
            caller = (i % 4 + i // 4 + 6 * (number - 1)) % 4
            due = (i // 4) * 10_000_000
        else:
            caller = (slot // (3 if short else 9) + group + 6 * (number - 1)) % 4
            due = group * 90_000_000
        result.append(Offer(CALLERS[caller], f"act{i}", due, slot == 0, flow))
    return result


def prepare(path, offers):
    queue = pw.CorrectionQueue.create(path)
    for offer in offers:
        flow = offer.flow
        t = flow.case
        opening = flow.messages[0]
        queue.register(opening.name, flow.menu, t.before, t.request, **t.options(opening.stage))
        if opening.choice == "all":
            result = submit(
                queue,
                opening.envelope,
                pw.CorrectionAction(
                    t.before,
                    t.request,
                    "all",
                    conversation=opening.name,
                    stage="short",
                    writer=t.writer,
                    latest=lambda case=t: case.grant(case.before),
                ),
            )
            require(result["outcome"] == "expanded", "opening did not expand")
    require(not entries(queue), "expected a fresh decision log")
    return queue


def submit(queue, packet, action):
    return queue.submit(
        packet,
        action.journal,
        action.request,
        action.selection,
        conversation=action.conversation,
        stage=action.stage,
        writer=action.writer,
        latest=action.latest,
    )


def audit(path, offers, receipts):
    """Check first-pass decisions, then simulate a restart with all confirmations lost."""
    queue = pw.CorrectionQueue(path)
    saved = entries(queue)
    accepted = sum(r is not None for r in receipts)
    require(len(saved) == accepted, "first-pass decision count changed")
    require(len({o.flow.messages[-1].name for o in offers}) == len(offers), "reused conversation")
    required = []
    last = {}
    for offer, receipt in zip(offers, receipts, strict=True):
        item = offer.flow.messages[-1]
        route = dict(conversation=item.name, stage=item.stage)
        if receipt is not None:
            seq = receipt["sequence"]
            require(
                type(seq) is int and last.get(offer.caller, 0) < seq <= accepted, "out of order"
            )
            last[offer.caller] = seq
            require(
                receipt == dict(**route, sequence=seq, outcome="recorded"), "wrong acknowledgement"
            )
            require(
                saved[seq - 1] == dict(**route, sequence=seq, selection=item.choice), "wrong choice"
            )
            outcome = "duplicate"
        else:
            seq = accepted + 1 + len(required)
            outcome = "recorded"
            required.append(dict(**route, sequence=seq, selection=item.choice))
        retry = submit(queue, offer.packet, offer.action())
        require(retry == dict(**route, sequence=seq, outcome=outcome), "wrong recovery receipt")
    require(entries(pw.CorrectionQueue(path)) == saved + required, "wrong recovered log")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "damaged database")
        require(not db.execute("PRAGMA foreign_key_check").fetchall(), "dangling decision")
    return dict(confirmed=accepted, busy=len(required), recovered=len(saved) + len(required))
