"""Derive accepted packets from explicit orders and schedule changes at known boundaries."""

import json

from premisewire import explain_build, pin_build

from ..build_answer.records import archive_rows, read_local, witnesses
from ..build_explanation.cases import stamp
from ..build_explanation.reference import ANSWERS, SIDES
from ..build_followup.reference import Choice, choices
from ..build_review.cases import capture, desk
from ..journal.schedules import require


def histories():
    for name, a, b, fixed, relation in (
        ("two", "QQ SS", "QQ SS", "", "before"),
        ("timeout", "QQQ TSS", "QQQ TSS", "", "before"),
        ("crossing", "QQQ QQS SSS", "QQQ QSS SSS", "", "before"),
        ("chain", "QQQ SSS", "QQQ SQQ SSQ SSS", "", "before"),
        ("tie", "QQQ SSS", "QQQ SSS", "left", "together"),
        ("separate", "QQQQ SSQQ SSSS", "QQQQ SQQQ SSQQ SSSQ SSSS", "", "before"),
    ):
        desks = [
            desk([capture(s) for s in codes.split()], fixed == side)
            for codes, side in zip((a, b), SIDES, strict=True)
        ]
        yield name, desks, relation


def _projection(basis, context, order, revision, omit=None):
    q = basis["question"]
    scope = dict(archive=q["side"] + "-log", revision=revision, explanation=stamp(basis))
    positions = {j: n for n, group in enumerate(order, 1) for j in group}
    if omit:
        positions[omit] = None
    row = dict(
        format="premisewire/build-publications/1",
        **scope,
        question=q,
        first=[positions[j] for j in q["jobs"]],
    )
    # An independent target identifies all positions, including unrequested jobs.
    target = stamp([scope["archive"], context, sorted(positions.items())])
    permission = dict(format="premisewire/build-archive/1", **scope, target=target)
    grant = dict(format="premisewire/build-lookup/1", **scope, record=stamp(row))
    state = dict(
        format="premisewire/build-authority/1",
        generation=revision,
        context=context,
        permission=permission,
        grant=grant,
    )
    return row, state


def reply(plan, grant, row):
    answer = read_local(row["first"])
    updated = plan["original"].copy()
    if answer is not None:
        updated.update(plan["outcomes"][answer])
    return dict(
        format="premisewire/build-followup-answer/1",
        plan=stamp(plan),
        grant=stamp(grant),
        answer=answer,
        updated=updated,
    )


def _chain(report, first, candidates, relation, *, revision=1, keep=None):
    choice = min(candidates, key=Choice.rank)
    q, other = report["question"], choice.question
    a, b = SIDES.index(q["side"]), SIDES.index(other["side"])
    orders = choice.witnesses[relation or "before"]
    # Incomplete controls omit one new position, never a repeated job.
    omit = None
    if relation is None:
        prior = set(q["jobs"]) if a == b else set()
        omit = min(set(other["jobs"]) - prior)
    ctx = report["context"]
    if keep:
        require(a != b, "cannot renew only one projection of the same journal")
        row, one = keep["rows"]["first"], keep["authority"]["first"]
    else:
        row, one = _projection(report, ctx, orders[a], revision, omit if a == b else None)
    require(read_local(row["first"]) == first["answer"], "first witness")
    first = dict(first, grant=stamp(one["grant"]))
    plan = dict(
        format="premisewire/build-followup/1",
        first=stamp(first),
        original=first["updated"],
        candidates=len(candidates),
        additional=choice.additional,
        question=other,
        outcomes=choice.outcomes,
    )
    next_row, two = _projection(plan, ctx, orders[b], revision, omit)
    if a == b:
        require(one["permission"]["target"] == two["permission"]["target"], "split journal")
    answer = reply(plan, two["grant"], next_row)
    require(answer["answer"] == relation, "second witness")
    authority = dict(format="premisewire/build-followup-authority/1", first=one, second=two)
    return dict(
        first=first,
        plan=plan,
        answer=answer,
        authority=authority,
        rows=dict(first=row, second=next_row),
    )


def _revise(report, desks, refs, old, index, *, gap=False):
    q = report["question"]
    side = SIDES.index(q["side"])
    order = witnesses(desks[side], q["jobs"])[index]
    row, one = _projection(report, report["context"], order, 2, q["jobs"][0] if gap else None)
    prior = json.loads(refs[3 if gap else index]["packet"])
    current = dict(prior, grant=stamp(one["grant"]))
    require(read_local(row["first"]) == current["answer"], "revised first answer")
    # The original second grant remains on file. Its plan is now obsolete.
    return dict(
        old,
        rows=dict(old["rows"], first=row),
        first=current,
        authority=dict(old["authority"], first=one),
    )


def _schedules(old, updates, corrected, gap, later):
    active = old["authority"]
    same = old["first"]["question"]["side"] == old["plan"]["question"]["side"]

    def trial(name, status, reads, source=old, *, opening=None, closing=None, at=0, fault=None):
        start = opening or source["authority"]
        targets = {k: source["authority"][k]["permission"]["target"] for k in ("first", "second")}
        if same:
            targets["second"] = targets["first"]
        return dict(
            name=name,
            status=status,
            reads=reads,
            opening=start,
            closing=closing or start,
            at=at,
            fault=fault,
            targets=targets,
            rows=source["rows"],
            current=source["answer"] if status in ("current", "replaced") else None,
            first=source["first"] if status == "replan" else None,
        )

    full = "A1A2A1A"
    yield trial("same", "current", full)
    raised = dict(active, first=dict(active["first"], generation=2))
    yield trial("reapproved", "current", full, opening=raised)
    for update in updates:
        name = "publish-" + (update["answer"]["answer"] or "gap")
        if same:
            yield trial(name, "replan", "A1A", update)
        else:
            yield trial(name, "replaced", full, update)
    yield trial("first-correction", "replan", "A1A", corrected)
    yield trial("first-gap", "replan", "A1A", gap)

    def withdraw(k):
        return dict(active, **{k: dict(active[k], generation=2, grant=None, permission=None)})

    for key in ("first", "second"):
        yield trial("withdraw-" + key, "withdrawn", "A", opening=withdraw(key))
    recaptured = dict(withdraw("first"), first=dict(withdraw("first")["first"], context=later))
    yield trial("new-poll", "recaptured", "A", opening=recaptured)
    for phase, reads in ((1, "A1A"), (2, "A1A2A"), (3, full)):
        for fault in ("offline", "target", "row"):
            name = f"{fault}-{phase}"
            yield trial(name, "unavailable", reads, fault=name)
        yield trial(
            f"withdraw-{phase}",
            "changed",
            reads,
            closing=withdraw("first" if phase == 2 else "second"),
            at=phase,
        )
        correction = corrected if phase != 2 else updates[0]
        yield trial(
            f"revision-{phase}", "changed", reads, closing=correction["authority"], at=phase
        )
    yield trial("generation", "changed", "A1A", closing=raised, at=1)
    yield trial(
        "withdraw-on-failure", "changed", "A1A", closing=withdraw("first"), at=1, fault="offline-1"
    )


def openings(name, desks, relation):
    series = [d["captures"] for d in desks]
    modes = {s + "_mode": d["mode"] for s, d in zip(SIDES, desks, strict=True)}
    host = pin_build(*series, **modes)
    report = explain_build(*series, expected=host)
    refs = archive_rows(report, *desks)
    index = ANSWERS.index(relation)
    first = json.loads(refs[index]["packet"])
    candidates = choices(desks, first)
    changed = (index + 1) % 3
    # The new context represents a real extra poll, not an arbitrary mismatched hash.
    again = [*series[0], series[0][-1]]
    if name == "timeout":
        again = [series[0][0], capture("TQQ"), series[0][1]]
    later = stamp(pin_build(again, series[1], **modes))
    for answer in (*ANSWERS, None):
        old = _chain(report, first, candidates, answer)
        same = old["first"]["question"]["side"] == old["plan"]["question"]["side"]
        updates = [
            _chain(report, first, candidates, key, revision=2, keep=None if same else old)
            for key in (*ANSWERS, None)
        ]
        correction = _revise(report, desks, refs, old, changed)
        gap = _revise(report, desks, refs, old, index, gap=True)
        bookmark = dict(
            format="premisewire/build-followup-bookmark/1",
            context=stamp(host),
            explanation=stamp(report),
            authority=old["authority"],
            **{k: stamp(old[k]) for k in ("first", "plan", "answer")},
        )
        trials = list(_schedules(old, updates, correction, gap, later))
        require(len(trials) == 28, "unexpected schedule count")
        yield dict(
            name=name + "-" + (answer or "gap"),
            series=series,
            modes=modes,
            host=host,
            report=report,
            old=old,
            bookmark=bookmark,
            trials=trials,
        )


def cases():
    for history in histories():
        yield from openings(*history)
