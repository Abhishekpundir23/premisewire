"""Fixed histories, independently computed answers and changes before display."""

import json

from premisewire import explain_build, pin_build

from ..build_answer.records import archive_rows
from ..build_explanation.cases import stamp
from ..build_review.cases import capture, desk
from ..journal.schedules import require

STAMP = "4f80c22ed26806948d528b557a398c371a11c931b3b62108b26b3160c60272c3"


def pairs():
    for name, commits, a, b in (
        ("unit-first", "left", "QQ QS SS", "QQ SS"),
        ("joint", "right", "QQ SS", "QQ SS"),
        ("two-gaps", "", "QQQ SQQ SSS", "QQQ SQQ SSS"),
        ("timeout", "left", "QQQ TQQ TSK", "QQQ QQQ RRQ TSK"),
        ("crossing-cuts", "", "QQQ QQS SSS", "QQQ QSS SSS"),
        ("wide", "left", "Q" * 16 + " " + "S" * 16, "Q" * 16 + " " + "S" * 16),
    ):
        left = desk([capture(s) for s in a.split()], commits == "left")
        right = desk([capture(s) for s in b.split()], commits == "right")
        yield name, left, right


def _publication(report, reference, revision):
    row = dict(reference["row"], revision=revision)
    grant = dict(reference["grant"], revision=revision, record=stamp(row))
    answer = dict(json.loads(reference["packet"]), grant=stamp(grant))
    # Opaque identifiers model which journal a host has independently approved.
    target = stamp([row["archive"], row["question"], row["first"]])
    permit = dict(
        format="premisewire/build-archive/1",
        explanation=stamp(report),
        archive=row["archive"],
        revision=revision,
        target=target,
    )
    authority = dict(
        format="premisewire/build-authority/1",
        generation=revision,
        context=report["context"],
        permission=permit,
        grant=grant,
    )
    return dict(row=row, authority=authority, answer=answer)


def _schedules(old, revisions, later):
    active = old["authority"]
    withdrawn = dict(active, generation=2, permission=None, grant=None)
    recaptured = dict(withdrawn, context=stamp(later))
    changed = next(r for r in revisions if r["row"]["first"] != old["row"]["first"])

    def trial(name, status, source=old, *, opening=None, closing=None, row=None, target=None):
        auth = opening or source["authority"]
        return dict(
            name=name,
            opening=auth,
            closing=closing or auth,
            row=row or source["row"],
            target=target or source["authority"]["permission"]["target"],
            status=status,
            current=source["answer"] if status in ("current", "replaced") else None,
        )

    yield trial("same", "current")
    for new in revisions:
        yield trial("revision-" + (new["answer"]["answer"] or "missing"), "replaced", new)
    yield trial("withdrawn", "withdrawn", opening=withdrawn)
    yield trial("new-poll", "recaptured", opening=recaptured)
    yield trial("outage", "unavailable", target="offline")
    yield trial(
        "different-journal", "unavailable", target=changed["authority"]["permission"]["target"]
    )
    yield trial("wrong-row", "unavailable", row=dict(old["row"], first=changed["row"]["first"]))
    yield trial("withdraw-during", "changed", closing=withdrawn)
    yield trial("poll-during", "changed", closing=recaptured)
    yield trial("correct-during", "changed", closing=changed["authority"])
    yield trial("generation-during", "changed", closing=dict(active, generation=3))
    yield trial("withdraw-on-outage", "changed", target="offline", closing=withdrawn)


def opening(name, a, b):
    series = [a["captures"], b["captures"]]
    modes = dict(left_mode=a["mode"], right_mode=b["mode"])
    host = pin_build(*series, **modes)
    report = explain_build(*series, expected=host)
    refs = archive_rows(report, a, b)
    require(len(refs) == 6, "missing archive witnesses")
    choices = [refs[0], refs[1], refs[2], refs[-1]]
    revisions = [_publication(report, ref, 2) for ref in choices]

    extended = series.copy()
    side = ("left", "right").index(report["question"]["side"])
    extended[side] = [*series[side], series[side][-1]]
    later = pin_build(*extended, **modes)
    require(stamp(later) != report["context"], "extra poll not bound")

    openings = []
    for ref in choices:
        old = _publication(report, ref, 1)
        grant = old["authority"]["grant"]
        bookmark = dict(
            format="premisewire/build-bookmark/1",
            archive=grant["archive"],
            revision=1,
            answer=stamp(old["answer"]),
            grant=stamp(grant),
        )
        trials = list(_schedules(old, revisions, later))
        require(len(trials) == 15, "expected fifteen schedules")
        openings.append(dict(old=old, bookmark=bookmark, trials=trials))
    return dict(name=name, modes=modes, series=series, host=host, report=report, openings=openings)
