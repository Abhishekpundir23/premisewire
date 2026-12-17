"""Measure flags on visible rows under different display acknowledgement policies."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import WireError
from premisewire.observer import RunObserver, build_feed
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore

from ..review_updates import _note, _reference, _samples


@dataclass(frozen=True)
class _View:
    revision: int
    visible: int | None = None  # Show at most this many rows from the front.
    reviewer: str = "alice"
    delivery: str = "save"
    reverse: bool = False
    # Only the first note changes metadata. The others are independent controls.
    version: int = 1
    grant: str = "both"
    confirmed: str | None = "status"
    instance: str = "original"


@dataclass(frozen=True)
class _Deliver:
    visit: int
    rejection: str | None = None
    reviewer: str = "alice"


def _schedules():
    """Integers publish a revision without preparing a new page."""
    yield "complete", "PPFPP", 3, [_View(i) for i in range(2, 6)]
    yield "partial", "PF", 20, [_View(2, 5), _View(2, reverse=True), _View(2)]
    yield "dropped", "PFF", 3, [_View(2, delivery="drop"), _View(3), _View(3)]
    yield "retry", "PFF", 3, [_View(2, delivery="lost_reply"), _View(3)]
    yield (
        "reordered",
        "PFPF",
        3,
        [
            _View(2, delivery="defer"),
            _View(3),
            _Deliver(1, "stale_head"),
            _View(3),
            _View(4),
        ],
    )
    yield (
        "advanced",
        "PFF",
        3,
        [
            _View(2, delivery="defer"),
            3,
            _Deliver(1, "stale_head"),
            _View(3),
            _View(3),
        ],
    )
    revoked = _View(2, version=2, grant="none")
    yield (
        "access",
        "PF",
        3,
        [
            _View(2, 1, delivery="defer"),
            revoked,
            _Deliver(1, "stale_access"),
            revoked,
            _View(2, version=3, confirmed=None),
            _View(2, version=4),
            _View(2, version=4),
        ],
    )
    replacement = _View(2, version=2, instance="replacement")
    yield (
        "replacement",
        "PF",
        3,
        [
            _View(2, 1, delivery="defer"),
            replacement,
            _Deliver(1, "stale_instance"),
            replacement,
        ],
    )
    yield (
        "reviewers",
        "PF",
        3,
        [
            _View(2, 1, delivery="defer"),
            _View(2, 0, reviewer="bob"),
            _Deliver(1, "wrong_reviewer", reviewer="bob"),
            _Deliver(1),
            _View(2, reviewer="bob"),
            _View(2),
        ],
    )
    yield "outage", "PF-FP", 3, [_View(2), _View(3, 1), _View(4), _View(4), _View(5)]


def _expected(history, note, prior):
    # This oracle derives verdict and receipt currency from required jobs. It
    # never consumes a desk decision, checkpoint, ticket or database record.
    decision, trigger = _reference(history, note, prior)
    label = {"clear": "clear", "repeat": "open"}.get(trigger, "new")
    return decision | dict(attention=label)


def _key(reviewer, note):
    return reviewer, note["id"], note["instance"]


class _Replay:
    """One authority per schedule. Reopen it at every preparation and acknowledgement."""

    def __init__(self, path, case, samples, count):
        TrackedTurnStore.create(path)
        self.path = path
        self.case = case
        self.samples = samples
        self.notes = [
            _note(case, samples, f"note-{i}", ("status", "receipt", "both")[i % 3])
            | dict(version=1)
            for i in range(count)
        ]
        self.shown = {}
        self.prepared = {}
        self.arrived = {}
        self.saved = {}
        self.visits = {}
        self.rows = []
        self.receipts = []

    def publish(self, revision):
        feed = build_feed(case_id=self.case, samples=self.samples[:revision])
        self.head = RunObserver(self.path).apply(feed, case_id=self.case, expected=feed["digest"])
        self.head.pop("outcome")
        if self.head["revision"] != revision or self.head["digest"] != feed["digest"]:
            raise ValueError("unexpected publication in display schedule")
        return feed

    def view(self, event):
        revision, reviewer = event.revision, event.reviewer
        feed = self.publish(revision)
        history = self.samples[:revision]
        notes = self.notes.copy()
        notes[0] = notes[0] | dict(
            version=event.version,
            grant=event.grant,
            confirmed=event.confirmed,
            instance=event.instance,
        )
        if event.reverse:
            notes.reverse()
        results = ReviewDesk(self.path).prepare(
            feed, case_id=self.case, reviewer=reviewer, expected=feed["digest"], notes=notes
        )
        visit = len(self.visits) + 1
        visible = []
        self.visits[visit] = reviewer, visible
        for pos, (note, row) in enumerate(zip(notes, results, strict=True)):
            key = _key(reviewer, note)
            stamp = dict(
                revision=revision,
                version=note["version"],
                grant=note["grant"],
                confirmed=note["confirmed"],
            )
            truth = _expected(history, note, self.shown.get(key))
            wanted = _expected(history, note, self.saved.get(key))
            if row != dict(**wanted, ticket=row["ticket"]):
                raise ValueError(f"unexpected desk decision for {self.case} visit {visit} {key}")
            labels = dict(
                prepare=_expected(history, note, self.prepared.get(key))["attention"],
                arrival=_expected(history, note, self.arrived.get(key))["attention"],
                confirmed=row["attention"],
            )
            self.prepared[key] = stamp
            displayed = event.visible is None or pos < event.visible
            if displayed:
                self.shown[key] = stamp
                visible.append((note, stamp, dict(id=note["id"], ticket=row["ticket"])))
            self.rows.append(
                dict(
                    visit=visit,
                    reviewer=reviewer,
                    revision=revision,
                    instance=note["instance"],
                    version=note["version"],
                    select=note["select"],
                    grant=note["grant"],
                    confirmed=note["confirmed"],
                    visible=displayed,
                    labels=labels,
                    **truth,
                )
            )
        if visible and event.delivery != "defer":
            arrival = _Deliver(visit, reviewer=reviewer)
            if event.delivery == "drop":
                self._record(arrival, reviewer, dict(dropped=len(visible)))
            else:
                self.deliver(arrival)
                if event.delivery == "lost_reply":
                    self.deliver(arrival)

    def _record(self, event, sender, outcomes):
        self.receipts.append(
            dict(
                visit=event.visit,
                after_visit=len(self.visits),
                published=self.head["revision"],
                sender=sender,
                reviewer=event.reviewer,
                outcomes=outcomes,
            )
        )

    def deliver(self, event):
        sender, batch = self.visits[event.visit]
        shown = [record for _, _, record in batch]
        # Arrival uses the named recipient, accepting every arriving record in
        # delivery order, even if it came from a different tab or reviewer.
        for note, stamp, _ in batch:
            self.arrived[_key(event.reviewer, note)] = stamp
        try:
            result = ReviewDesk(self.path).confirm(
                case_id=self.case, reviewer=event.reviewer, shown=shown
            )
        except WireError:
            if event.rejection is None:
                raise
            outcomes = {event.rejection: len(batch)}
        else:
            wanted = []
            for note, stamp, _ in batch:
                key = _key(event.reviewer, note)
                outcome = "duplicate" if self.saved.get(key) == stamp else "saved"
                wanted.append(dict(id=note["id"], outcome=outcome))
                self.saved[key] = stamp
            if event.rejection is not None or result != wanted:
                raise ValueError(f"unexpected acknowledgement in {self.case} for {event}")
            outcomes = Counter(r["outcome"] for r in result)
        self._record(event, sender, outcomes)


def _score(rows, receipts):
    visible = [r for r in rows if r["visible"]]
    truth = {i for i, r in enumerate(visible) if r["attention"] == "new"}
    outcomes = Counter()
    misdirected = 0
    for record in receipts:
        outcomes.update(record["outcomes"])
        if record["sender"] != record["reviewer"]:
            misdirected += sum(record["outcomes"].values())
    if misdirected != outcomes["wrong_reviewer"]:
        raise ValueError("incorrect reviewer in the display schedule")
    methods = {}
    for method in ("prepare", "arrival", "confirmed"):
        flags = {i for i, r in enumerate(visible) if r["labels"][method] == "new"}
        methods[method] = dict(
            flags=len(flags),
            missed=len(truth - flags),
            repeats=len(flags - truth),
            wrong_reviewer_writes=misdirected if method == "arrival" else 0,
        )
    return dict(
        prepared=len(rows),
        visible=len(visible),
        attention=Counter(r["attention"] for r in visible),
        confirmations=outcomes,
        methods=methods,
    )


def benchmark(*, details=False):
    """Compare each policy to the rows the reviewer actually saw, including lost receipts."""
    schedules = {}
    rows, receipts = [], []
    with TemporaryDirectory() as directory:
        for run, (case, states, count, events) in enumerate(_schedules(), 9201):
            replay = _Replay(Path(directory) / f"{case}.db", case, _samples(run, states), count)
            for event in events:
                if isinstance(event, _View):
                    replay.view(event)
                elif isinstance(event, _Deliver):
                    replay.deliver(event)
                else:
                    replay.publish(event)
                if RunObserver(replay.path).head(case_id=case) != replay.head:
                    raise ValueError(f"review altered the published history in {case}")
            schedules[case] = _score(replay.rows, replay.receipts)
            if details:
                schedules[case].update(rows=replay.rows, deliveries=replay.receipts)
            rows.extend(replay.rows)
            receipts.extend(replay.receipts)
    return dict(totals=_score(rows, receipts), schedules=schedules)
