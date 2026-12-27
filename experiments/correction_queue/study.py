"""Replay duplicate, crossed and delayed correction deliveries against the same openings."""

import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from premisewire.protocol import decode

from ..correction_choices.study import Trial
from ..correction_expansion import study as previous
from ..journal.schedules import require

ROOT = Path(__file__).parent
STAGES = ("short", "all", "expanded")
POLICIES = ("raw", "routed", "worker", "reply_set", "conversation_set", "queue")
# (worker, conversation index), with each row representing one worker lifetime.
SCHEDULE = (((0, 0), (0, 0), (1, 1), (1, 0)), ((0, 1), (1, 0)))


def fingerprint():
    package = Path(pw.__file__).parent
    files = [
        ROOT / "PLAN.md",
        ROOT / "study.py",
        package / "correction_queue.py",
        package / "correction_submission.py",
        ROOT.parents[1] / "integrations/node/correction-submission.mjs",
    ]
    hashes = {f.name: sha256(f.read_bytes()).hexdigest() for f in files}
    hashes["prior"] = previous.fingerprint()
    return sha256(previous.wire(hashes)).hexdigest()


@dataclass(frozen=True)
class Action:
    case: Trial
    stage: str
    menu: bytes
    more: bytes | None
    display: bytes | None
    selection: str | None

    def reply(self, choice):
        t = self.case
        if self.stage == "expanded":
            value = pw.answer_expanded_choices(
                self.display,
                self.menu,
                self.more,
                t.before,
                t.request,
                choice,
                **previous.access(t),
            )
        else:
            value = pw.answer_correction_choices(
                self.menu, t.before, t.request, choice, **t.options(self.stage)
            )
        return previous.wire(value)

    def verify(self, raw, journal, latest):
        t = self.case
        opts = dict(writer=t.writer, latest=latest)
        if self.stage == "expanded":
            return pw.verify_expanded_choice(
                raw, self.display, self.menu, self.more, journal, t.request, self.selection, **opts
            )
        return pw.verify_correction_choice(
            raw, self.menu, journal, t.request, self.selection, view=self.stage, **opts
        )

    def submit(self, queue, data, name, journal, latest):
        return queue.submit(
            data,
            journal,
            self.case.request,
            self.selection,
            conversation=name,
            stage=self.stage,
            writer=self.case.writer,
            latest=latest,
        )


def action(t, stage):
    view = "all" if stage == "all" else "short"
    menu = pw.correction_choices(t.before, t.request, **t.options(view))
    choice = t.gold if stage != "short" or t.gold in menu["choices"] else None
    raw = previous.wire(menu)
    more = display = None
    if stage == "expanded":
        more = previous.regular_reply(t, menu, "all")
        display = previous.wire(
            pw.expand_correction_choices(raw, more, t.before, t.request, **previous.access(t))
        )
    return Action(t, stage, raw, more, display, choice)


def packet(raw, name, stage):
    return previous.wire(pw.correction_submission(raw, conversation=name, stage=stage))


def accepted(call, *args, **kwargs):
    try:
        call(*args, **kwargs)
    except pw.WireError:
        return 0
    return 1


def stale(queue, a, name, data, counts):
    t = a.case
    for journal, latest in (
        (t.before, lambda: None),
        (t.before, lambda: t.grant(t.before, 2)),
        (t.after, lambda: t.grant(t.after)),
    ):
        raw = pw.read_correction_submission(data, conversation=name, stage=a.stage)
        counts["stale_attempts"] += 1
        counts["stale_verified"] += accepted(a.verify, raw, journal, latest)
        counts["stale_queued"] += accepted(a.submit, queue, data, name, journal, latest)


def expand(queue, a, name):
    t = a.case
    data = packet(a.more, name, "short")
    return queue.submit(
        data, t.before, t.request, "all", conversation=name, stage="short", **previous.access(t)
    )


def prepare(queue, a, name, data, counts):
    t = a.case
    view = "all" if a.stage == "all" else "short"
    queue.register(name, a.menu, t.before, t.request, **t.options(view))
    if a.more is not None:
        counts["early_attempts"] += 1
        counts["early_accepted"] += accepted(
            a.submit, queue, data, name, t.before, previous.access(t)["latest"]
        )
        counts["inner_bytes"] += len(a.more)
        counts["routed_bytes"] += len(packet(a.more, name, "short"))
        require(expand(queue, a, name)["outcome"] == "expanded", "Show all did not advance")
        require(
            expand(queue, a, name)
            == dict(conversation=name, stage="short", outcome="duplicate", sequence=None),
            "duplicate Show all advanced a second time",
        )
    require(queue.status(name) == dict(stage=a.stage, sequence=None), "unexpected opening stage")
    stale(queue, a, name, data, counts)


def replay_pair(path, a, names, totals, counts, expected, seen_replies):
    t = a.case
    raw = a.reply(a.selection)
    packets = {name: packet(raw, name, a.stage) for name in names}
    require(len(set(packets.values())) == 2, "route lost the conversation")
    queue = pw.CorrectionQueue(path)
    latest = previous.access(t)["latest"]
    for name, data in packets.items():
        counts["inner_bytes"] += len(raw)
        counts["routed_bytes"] += len(data)
        prepare(queue, a, name, data, counts)
    for source, dest in zip(names, names[::-1], strict=True):
        wrong = packets[source]
        counts["crossed_attempts"] += 1
        counts["crossed_raw"] += accepted(a.verify, raw, t.before, latest)
        counts["crossed_routed"] += accepted(
            pw.read_correction_submission, wrong, conversation=dest, stage=a.stage
        )
        counts["crossed_queue"] += accepted(a.submit, queue, wrong, dest, t.before, latest)

    saved = {}
    for lifetime in SCHEDULE:
        workers = [pw.CorrectionQueue(path), pw.CorrectionQueue(path)]
        memory = [set(), set()]
        for worker, index in lifetime:
            name = names[index]
            data = packets[name]
            verified = a.verify(raw, t.before, latest)
            require(verified["selection"] == a.selection, "different baseline choice")
            totals["raw"][name] += 1
            require(
                pw.read_correction_submission(data, conversation=name, stage=a.stage) == raw,
                "different routed reply",
            )
            totals["routed"][name] += 1
            if name not in memory[worker]:
                memory[worker].add(name)
                totals["worker"][name] += 1
            # The same raw reply is shared by the pair, but each conversation has its own ID.
            if raw not in seen_replies:
                seen_replies.add(raw)
                totals["reply_set"][name] += 1
            first = name not in saved
            if first:
                totals["conversation_set"][name] += 1
                saved[name] = len(expected) + 1
                expected.append(
                    dict(
                        sequence=saved[name],
                        conversation=name,
                        stage=a.stage,
                        selection=a.selection,
                    )
                )
            result = a.submit(workers[worker], data, name, t.before, latest)
            if result["outcome"] == "recorded":
                totals["queue"][name] += 1
            require(
                result
                == dict(
                    conversation=name,
                    stage=a.stage,
                    sequence=saved[name],
                    outcome="recorded" if first else "duplicate",
                ),
                "wrong acknowledgement",
            )
    other = None if a.selection else decode(a.display or a.menu)["choices"][0]
    changed = a.reply(other)
    for name, data in packets.items():
        stale(queue, a, name, data, counts)
        counts["conflict_attempts"] += 1
        counts["conflict_accepted"] += accepted(
            queue.submit,
            packet(changed, name, a.stage),
            t.before,
            t.request,
            other,
            conversation=name,
            stage=a.stage,
            **previous.access(t),
        )
        if a.more is not None:
            require(
                expand(queue, a, name)
                == dict(conversation=name, stage="short", outcome="duplicate", sequence=None),
                "delayed Show all acknowledged the final answer",
            )
        require(
            queue.status(name) == dict(stage="recorded", sequence=saved[name]),
            "final stage changed",
        )


def costs(events, names):
    require(events.keys() <= names, "unexpected conversation")
    return dict(
        entries=sum(events.values()),
        missing=len(names - events.keys()),
        extra=sum(n - 1 for n in events.values()),
    )


def study(*, storage=False):
    stamp = fingerprint()
    counts = Counter()
    totals = {key: Counter() for key in POLICIES}
    expected = []
    seen_replies = set()
    with TemporaryDirectory() as folder:
        path = Path(folder) / "reviews.db"
        queue = pw.CorrectionQueue.create(path)
        empty = path.stat().st_size
        pairs = 0
        for t in previous.trials():
            for stage in STAGES:
                names = [f"case-{pairs:02d}-{suffix}" for suffix in "ab"]
                if pairs % 2:
                    names.reverse()
                replay_pair(path, action(t, stage), names, totals, counts, expected, seen_replies)
                pairs += 1
        rows = []
        while page := queue.entries(after=len(rows), limit=17):
            require(page == expected[len(rows) : len(rows) + len(page)], "out-of-order review page")
            rows.extend(page)
        require(rows == expected and len(rows) == 2 * pairs, "missing or extra entries")
        with closing(sqlite3.connect(path)) as db:
            stored = db.execute("""SELECT SUM(length(menu)),SUM(length(more)),SUM(length(display))
                                  FROM conversations""").fetchone()
            page_size = db.execute("PRAGMA page_size").fetchone()[0]
        names = {row["conversation"] for row in expected}
        reports = {key: costs(events, names) for key, events in totals.items()}
        require(
            reports["queue"] == reports["conversation_set"] and len(names) == len(rows),
            "different queue results",
        )
        require(
            not any(
                counts[key]
                for key in (
                    "crossed_queue",
                    "crossed_routed",
                    "stale_verified",
                    "stale_queued",
                    "early_accepted",
                    "conflict_accepted",
                )
            ),
            "unexpected acceptance",
        )
        result = dict(
            study=stamp,
            pairs=pairs,
            policies=reports,
            checks=counts,
            retained_bytes=dict(zip(("menu", "more", "display"), stored, strict=True)),
        )
        if storage:
            result["sqlite"] = dict(
                version=sqlite3.sqlite_version,
                empty=empty,
                populated=path.stat().st_size,
                page_size=page_size,
            )
    require(fingerprint() == stamp, "study changed during replay")
    return result
