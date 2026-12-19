"""Compare a receiver's atomic views with individual messages and a missing boundary."""

from collections import Counter
from hashlib import sha256

from premisewire import canonical, trace_changes, trace_visibility

from ..changes.oracle import size
from ..changes.scenarios import CORPUS, cases
from .reference import Reference, boundaries, findings, pairs, partitions

QUESTIONS = ("changed", "returned", "conflict", "evidence_only")


def _scores():
    return dict(
        trials=0,
        commits=0,
        different=0,
        alerts={k: Counter(required=0, missed=0, extra=0) for k in QUESTIONS},
    )


def _tally(stats, expected, guess, commits):
    stats["trials"] += 1
    stats["commits"] += commits
    stats["different"] += int(expected != guess)
    for k, row in stats["alerts"].items():
        hit = expected[k] == "yes"
        row["required"] += int(hit)
        row["missed"] += int(hit and guess[k] == "no")
        row["extra"] += int(not hit and guess[k] == "yes")


def _check(ref, start, bounds):
    expected, log = ref.report(start, bounds)
    report = trace_visibility(
        (ref.policy, start), (ref.policy, tuple(ref.events.values())), ref.goal, boundaries=bounds
    )
    if canonical(report) != canonical(expected):
        raise ValueError(f"visibility differs from application at {ref.name}")
    return report, log


def _losses(ref, start, groups, expected, stats):
    for lost in range(1, len(groups)):
        report, log = _check(ref, start, boundaries(groups, lost))
        # The tempting shortcut masks the recording error and treats the
        # remaining endpoints as consecutive committed states.
        _tally(stats["assume_commit"], expected, findings(log), len(groups))
        for key, value in report["findings"].items():
            if value == "yes" and expected[key] != "yes":
                raise ValueError("gap falsely confirms a finding")
            stats["answers"][key][value] += 1
            if value == "unknown" and expected[key] == "yes":
                stats["answers"][key]["unconfirmed_positive"] += 1


def _measure(ref, start, path, stats):
    order = [e.id for e in path]
    replay = trace_changes(
        (ref.policy, start), (ref.policy, tuple(ref.events.values())), ref.goal, order=order
    )
    outcomes = {"always": "yes", "never": "no"}
    per_event = {k: outcomes[f["result"]] for k, f in replay["findings"].items()}
    paired = pairs(path)
    for groups in partitions(path):
        bounds = boundaries(groups)
        report, log = _check(ref, start, bounds)
        expected = report["findings"]
        _tally(stats["partitions"], expected, per_event, len(groups))
        _losses(ref, start, groups, expected, stats["loss"])
        if len(groups) == len(path) and per_event != expected:
            raise ValueError("individual commits differ from per-message replay")
        if groups == paired:
            _tally(stats["pairs"], expected, per_event, len(groups))
            stats["pair_bytes"].update(
                order=size(order),
                boundaries=size(bounds),
                application_log=size(log),
                message_report=size(replay),
                visibility_report=size(report),
            )
            row = dict(
                case=ref.name,
                opening=[e.id for e in start],
                order=order,
                per_event=per_event,
                paired=expected,
                statuses=[r["status"] for r in log],
                interior=[s["interior"] for s in report["steps"]],
            )
    return row


def study(*, details=False):
    stats = dict(
        corpus_sha256=sha256(CORPUS.read_bytes()).hexdigest(),
        cases=0,
        openings=0,
        pairs=_scores(),
        partitions=_scores(),
        pair_bytes=Counter(),
        loss=dict(
            assume_commit=_scores(),
            answers={k: Counter(yes=0, unknown=0, unconfirmed_positive=0) for k in QUESTIONS},
        ),
    )
    rows = []
    for case in cases():
        ref = Reference(case)
        stats["cases"] += 1
        for start, orders in ref.windows:
            if not start:
                continue
            stats["openings"] += 1
            rows.extend(_measure(ref, start, p, stats) for p in orders)
    if details:
        stats["rows"] = rows
    return stats
