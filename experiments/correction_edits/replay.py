"""Follow each original choice through a real approval, restart and second reader."""

from dataclasses import asdict, replace
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

import premisewire as pw
from premisewire.protocol import decode

from ..journal.schedules import reject, require
from .cases import word


def wire(obj):
    return pw.canonical(obj).encode()


def record(case, root):
    policy = pw.Policy("review", dict.fromkeys(("qa", "audit"), ("item.pass", "nearby.pass")), ())
    receiver = "desk"
    replica = pw.Replica(root / "writer.db", policy)
    queue = pw.CorrectionQueue.create(root / "review.db")
    for writer, item, passed, name in case.reports:
        value = item if passed else "!" + item
        event = replica.record(writer, "assert", value, f"The {name} {word(passed)}.")
        if writer == "qa" and item == "item.pass":
            target = event.id

    before = replica.journal(receiver)
    request = f"Review my report for the {case.subject}."

    def latest():
        return dict(scope="correction-choices", pin=before.pin, writer="qa", generation=1)

    def permission():
        return dict(
            scope="correction-write", pin=replica.journal(receiver).pin, writer="qa", generation=1
        )

    display = dict(writer="qa", latest=latest, view="all")
    menu = wire(pw.correction_choices(before, request, **display))
    queue.register(case.name, menu, before, request, **display)
    reply = wire(pw.answer_correction_choices(menu, before, request, target, **display))
    route = dict(conversation=case.name, stage="all")
    submission = wire(pw.correction_submission(reply, **route))
    receipt = queue.submit(submission, before, request, target, **route, writer="qa", latest=latest)
    require(receipt["outcome"] == "recorded" and receipt["sequence"] == 1, "review failed")
    replacement = None if case.withdraw else ("!item.pass" if case.passed else "item.pass")
    edit = pw.CorrectionEdit(
        **route,
        sequence=receipt["sequence"],
        writer="qa",
        target=target,
        request=request,
        replacement=replacement,
        evidence=case.evidence,
    )
    access = dict(receiver=receiver, latest=latest, permission=permission)
    change = pw.preview_correction(replica, queue, edit, **access)
    require(change["prior"] == case.prior and change["status"] == case.expected, "wrong preview")
    packet = wire(change)
    reject(pw.confirm_correction, replica, queue, edit, packet, **access, approved=False)
    reject(
        pw.confirm_correction,
        replica,
        queue,
        edit,
        packet,
        **dict(access, permission=lambda: None),
        approved=True,
    )
    require(replica.journal(receiver).pin == before.pin, "preview changed evidence")
    pw.confirm_correction(replica, queue, edit, packet, **access, approved=True)
    # The first result is lost. Reopen both stores before using the receipt.
    replica = pw.Replica(root / "writer.db", policy)
    queue = pw.CorrectionQueue(root / "review.db")
    result = pw.confirm_correction(replica, queue, edit, packet, **access, approved=True)
    require(result == dict(outcome="duplicate", change=change), "retry changed the decision")
    after = replica.journal(receiver)
    delta = after.update(before.pin)
    closing = before.apply(delta, target=after.pin)
    context = dict(review_id=pw.correction_queue_id(queue), generation=1)
    verify = pw.verify_correction_change
    require(verify(packet, before, closing, edit, **context) == change, "independent replay failed")
    reject(verify, packet, before, before, edit, **context)
    reject(verify, packet, before, closing, edit, **dict(context, generation=2))
    reject(verify, packet, before, closing, replace(edit, evidence="Different"), **context)
    return dict(
        policy=asdict(policy),
        receiver=receiver,
        opening=before.pin,
        closing=after.pin,
        initial=before.update().hex(),
        delta=delta.hex(),
        packet=packet.decode(),
        edit=asdict(edit),
        queue=context["review_id"],
    )


def replay(cases):
    vectors = []
    for case in cases:
        with TemporaryDirectory() as folder:
            vectors.append(record(case, Path(folder)))
    proc = run(
        ["node", Path(__file__).with_name("peer.mjs")],
        input=wire(vectors),
        capture_output=True,
        timeout=60,
    )
    require(proc.returncode == 0, "Node rejected a case")
    results = decode(proc.stdout)
    require(results == [c.expected for c in cases], "peer answer mismatch")
    return results
