"""Compare publication order on synthetic run histories and real tracked turns."""

from collections import Counter
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire.clarify import clarification_reply
from premisewire.observer import RunObserver, build_feed
from premisewire.pilot_demo import demo_plan
from premisewire.tracked import TrackedTurnStore

_METHODS = ("arrival", "contiguous", "ranked", "observer")


def _scripts():
    cases = {item["id"]: item for item in demo_plan()["cases"]}

    def history(index):
        first, second = (cases[f"run-{index:02}-{n}"] for n in (1, 2))
        if first["after"] != second["before"]:
            raise ValueError("expected a connected history")
        return [first["before"], first["after"], second["after"]]

    receipt = history(2)
    yield "progress", history(3), (1, 2, 3)
    yield "rerun", history(8), (1, 2, 3)
    yield "receipt", receipt, (1, 2, 3)
    yield "outage", [receipt[0], None, receipt[0]], (1, 2, 3)
    yield "repeat", history(1), (2, 2, 3)
    yield "gap", history(8), (1, 3)
    yield "hidden", receipt, (1, 2)


def _pin(sample):
    return None if sample is None else sample["fingerprint"]


def _fields(first, sample):
    if sample is None:
        return None
    return dict(status=sample["status"], receipt_current=first["receipt"] == sample["receipt"])


def _control(method, seen, current):
    if method == "arrival":
        return seen[-1]
    if method == "ranked":
        return max(seen)
    # Buffer out-of-order packets until all intermediate packets arrive separately.
    while current + 1 in seen:
        current += 1
    return current


def _run(path, method, source, packets, order):
    store = TrackedTurnStore.create(path, clock=lambda: 100)
    observer = RunObserver(path)
    first = source[0]
    heads, turns = [], []
    head = revision = 0
    # The final read has no intervening delivery. It measures the settled projection.
    for step, rank in enumerate((1, *order, None)):
        previous = head
        opening = source[head - 1] if head else None
        key = dict(session="desk", turn=f"turn-{step}")
        if opening is not None:
            question = store.issue(
                **key,
                case_id="parcel",
                revision=revision,
                mode="direct",
                anchor="status",
                baseline=_pin(first),
                observed=_pin(opening),
                grant="both",
                expires_at=200,
            )
            reply = clarification_reply(question, "both")

        if rank is not None:
            if method == "observer":
                feed, expected = packets[rank]
                result = observer.apply(feed, case_id="parcel", expected=expected)
                head = revision = result["revision"]
            else:
                head = _control(method, (1, *order[:step]), previous)
                # Arrival uses a local counter, even for an older packet.
                if method == "arrival":
                    revision += head != previous
                else:
                    revision = head
                store.publish(
                    case_id="parcel", revision=revision, fingerprint=_pin(source[head - 1])
                )
            saved = store.head(case_id="parcel")
            if (saved["revision"], saved["fingerprint"]) != (revision, _pin(source[head - 1])):
                raise ValueError("publication differs from the stored evidence")
            if not step:
                continue
            heads.append(head)

        current = source[head - 1]
        outcome = answer = None
        if opening is not None:
            result = store.finish(
                reply,
                **key,
                confirmed="both",
                load=lambda opening=opening: (first, opening),
                latest=lambda current=current: _pin(current),
            )
            outcome, answer = result["outcome"], result["answer"]
            if previous == head:
                if outcome != "answered" or answer != _fields(first, current):
                    raise ValueError("wrong response at a stable head")
            elif (
                outcome != ("unavailable" if current is None else "superseded")
                or answer is not None
            ):
                raise ValueError("changed publication must withhold the answer")
        if rank is not None:
            turns.append(outcome)
    return dict(heads=heads, turns=turns, answer=answer)


def _score(counts, source, order, row):
    prior = highest = 1
    for rank, head, turn in zip(order, row["heads"], row["turns"], strict=True):
        retry = turn in ("superseded", "unavailable")
        counts.update(
            reversions=head < prior,
            blocked=rank > highest and head != rank,
            behind=head < max(rank, highest),
            questions=turn is not None,
            reasks=retry,
            avoidable_reasks=retry and prior == highest and rank <= highest,
        )
        prior = head
        highest = max(highest, rank)
    counts.update(
        wrong_final=prior != highest,
        missed_source=prior != len(source),
        wrong_fields=row["answer"] is not None and row["answer"] != _fields(source[0], source[-1]),
        unavailable=row["answer"] is None,
    )


def benchmark(*, details=False):
    """Replay every distinct delivery order, using scripted source positions as labels."""
    totals = {method: Counter() for method in _METHODS}
    rows = {}
    deliveries = advances = 0
    with TemporaryDirectory() as root:
        for name, source, ranks in _scripts():
            packets = {}
            # Prepare only authorized prefixes. The hidden final change never reaches the collector.
            for rank in sorted({1, *ranks}):
                samples = source[:rank]
                if name == "repeat" and rank >= 2:
                    samples.insert(2, samples[1])
                feed = build_feed(case_id="parcel", samples=samples)
                if feed["samples"] != source[:rank]:
                    raise ValueError("unexpected normalization of repeated polls")
                packets[rank] = (feed, feed["digest"])
            for order in sorted(set(permutations(ranks))):
                schedule = name + "-" + "".join(map(str, order))
                deliveries += len(order)
                advances += sum(rank > max((1, *order[:i])) for i, rank in enumerate(order))
                rows[schedule] = dict(
                    source=[
                        dict(attempt=s["attempt"], fingerprint=_pin(s), **_fields(source[0], s))
                        if s is not None
                        else None
                        for s in source
                    ],
                    order=list(order),
                    methods={},
                )
                for method in _METHODS:
                    path = Path(root) / f"{schedule}-{method}.db"
                    row = _run(path, method, source, packets, order)
                    rows[schedule]["methods"][method] = row
                    _score(totals[method], source, order, row)
    report = dict(schedules=len(rows), deliveries=deliveries, advances=advances, methods=totals)
    if details:
        report["details"] = rows
    return report
