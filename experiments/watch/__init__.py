"""Reconstruct every visible change after a saved opening and check the work done."""

from collections import Counter
from hashlib import sha256

from premisewire import Watch

from ..changes.scenarios import CORPUS, cases
from ..journal.schedules import reject, require
from ..visibility.reference import partitions
from .reference import Reference, atoms
from .releases import releases


def _receipts(watch, expected):
    require({g: watch.receipt(g) for g in watch.goals} == expected, "receipt mismatch")


def _successive(ref, groups, watch, expected):
    """Compare sustained use and one transfer across the same publications."""
    work = Counter()
    for i, step in enumerate(expected["steps"], 1):
        next_journal, _ = ref.journals(groups, i)
        cached = i % 2 == 0
        data = next_journal.update(watch.pin, cached=cached)
        cache = next_journal.events if cached else None
        watch, report = watch.advance(data, target=next_journal.pin, cache=cache)
        require(report["steps"] == [step], "separate publication differs")
        _receipts(watch, ref.receipts[len(next_journal.events)])
        work.update(report["work"])
    require(watch.pin == expected["target"] and work == expected["work"], "stream differs")


def trial(ref, groups, cut, lost=None, *, interrupt=False):
    start, end = ref.journals(groups, cut, lost)
    expected = ref.expected(start, end, lost)
    initial = Watch(start, ref.goals)
    if cut == 0 and lost is None:
        _successive(ref, groups, initial, expected)
    for cached in (False, True):
        wire = end.update(start.pin, cached=cached)
        options = dict(target=end.pin, cache=ref.events if cached else None)
        if interrupt:
            # The first publication is intact. The second lacks its final byte.
            reject(initial.advance, wire[:-1], **options)
            require(initial.pin == start.pin, "partial delivery advanced the watch")
            _receipts(initial, ref.receipts[len(start.events)])
        fresh, report = initial.advance(wire, **options)
        require(report == expected and fresh.pin == end.pin, "incremental report differs")
        _receipts(fresh, ref.receipts[len(ref.events)])
        _receipts(initial, ref.receipts[len(start.events)])
    answers = expected["answers"]
    steps = expected["steps"]
    return dict(
        intervals=1,
        goals=len(ref.goals),
        steps=len(steps),
        events=expected["events"],
        rule_baseline=len(steps) * len(ref.rules),
        receipt_hashes=sum(len(r["facts"]) for r in ref.receipts[len(ref.events)].values()),
        verdicts=sum(c["change"] == "verdict" for s in steps for c in s["changes"].values()),
        evidence=sum(c["change"] == "evidence" for s in steps for c in s["changes"].values()),
        returns=sum(a["findings"]["returned"] == "yes" for a in answers.values()),
        unresolved=sum(v == "unknown" for a in answers.values() for v in a["findings"].values()),
        **expected["work"],
    )


def measure(fixture):
    name, policy, events, goal, final = fixture
    ref = Reference(policy, events, atoms(policy))
    require(ref.position(len(events))[goal]["status"] == final, "fixture label mismatch")
    for groups in partitions(events):
        for cut in range(len(groups)):
            for gap in range(len(groups) - cut):
                yield dict(
                    case=name,
                    groups=list(map(len, groups)),
                    cut=cut,
                    gap=gap,
                    counts=trial(ref, groups, cut, gap or None),
                )


def study(*, details=False):
    summaries = {"complete": Counter(), "gap": Counter()}
    fixtures = list(cases())
    rows = []
    for fixture in fixtures:
        for row in measure(fixture):
            summaries["gap" if row["gap"] else "complete"].update(row["counts"])
            if details:
                rows.append(row)
    result = dict(
        corpus_sha256=sha256(CORPUS.read_bytes()).hexdigest(),
        cases=len(fixtures),
        counts=summaries,
        releases={
            name: trial(ref, groups, 1, interrupt=name == "separate")
            for name, ref, groups in releases()
        },
    )
    if details:
        result["rows"] = rows
    return result
