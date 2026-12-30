"""Display East and West export decisions together at one checked publication."""

import argparse
import sys
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_answer_demo import encode


def approve(source, queue, goal, i):
    """Record and explicitly approve the fictional QA correction for one export."""
    target = source.record("qa", "assert", "!" + goal, f"Export {i} was incomplete.").id
    before = source.journal("desk")
    request = f"Review my export {i} report."

    def choices():
        return dict(scope="correction-choices", pin=before.pin, writer="qa", generation=1)

    def permission():
        return dict(
            scope="correction-write", pin=source.journal("desk").pin, writer="qa", generation=1
        )

    display = dict(writer="qa", latest=choices, view="all")
    menu = encode(pw.correction_choices(before, request, **display))
    route = dict(conversation=f"export{i}", stage="all")
    queue.register(route["conversation"], menu, before, request, **display)
    reply = encode(pw.answer_correction_choices(menu, before, request, target, **display))
    submission = encode(pw.correction_submission(reply, **route))
    saved = queue.submit(submission, before, request, target, **route, writer="qa", latest=choices)
    edit = pw.CorrectionEdit(
        **route,
        sequence=saved["sequence"],
        writer="qa",
        target=target,
        request=request,
        replacement=goal,
        evidence=f"Export {i} finished successfully.",
    )
    access = dict(receiver="desk", latest=choices, permission=permission)
    data = encode(pw.preview_correction(source, queue, edit, **access))
    pw.confirm_correction(source, queue, edit, data, **access, approved=True)
    return dict(
        data=data,
        before=before,
        after=source.journal("desk"),
        edit=edit,
        review_id=pw.correction_queue_id(queue),
        generation=1,
    )


def grant(original, generation=1):
    """Bind a display grant to a trusted approved packet, independent of any peer reply."""
    from premisewire.protocol import decode

    data = original["data"]
    change = decode(data)
    return dict(
        correction=sha256(data).hexdigest(),
        goal=change["goal"],
        after=original["after"].pin,
        generation=generation,
    )


def review(root, revoked):
    goals = ("east.pass", "west.pass")
    policy = pw.Policy("exports", dict(qa=goals, audit=goals), ())
    source = pw.Replica(root / "source.db", policy)
    queue = pw.CorrectionQueue.create(root / "queue.db")
    originals = [approve(source, queue, goal, i) for i, goal in enumerate(goals)]
    opening = source.journal("desk")
    store = pw.JournalStore(root / "desk.db", policy, "desk")
    store.apply(opening.update(), target=opening.pin)
    permissions = [grant(item) for item in originals]
    with ExitStack() as stack:
        readers = tuple(stack.enter_context(pw.prepare_correction(**item)) for item in originals)
        observer = stack.enter_context(pw.observe_replica(source, "desk", opening=opening.pin))
        fetches = 0

        def latest():
            # One synchronous owner controls publication and all access changes here.
            if any(row is None for row in permissions):
                return None
            return dict(
                scope="correction-group",
                receiver="desk",
                pin=observer.pin(),
                grants=[row.copy() for row in permissions],
            )

        def fetch(saved, target):
            nonlocal fetches
            fetches += 1
            # This desk also has independent permission to store the whole journal.
            return observer.fetch(saved, target)

        def show():
            group = pw.refresh_correction_group(readers, store, latest=latest, fetch=fetch)
            print("    ".join(f"{row['goal']} {row['status']}" for row in group["answers"]))
            return encode(group)

        show()
        source.record("audit", "assert", "!east.pass", "Audit found a missing tile.")
        print("Audit published a report. The dashboard missed the delivery.")
        saved = show()
        print(f"Journal updates fetched    {fetches}")
        permissions[1] = None if revoked else grant(originals[1], generation=2)
        if not revoked:
            try:
                pw.verify_correction_group(saved, readers, store.read(), latest=latest)
            except pw.WireError:
                print("West access renewed. The previous group was rejected.")
            else:
                raise pw.WireError("Unexpected receipt")
        show()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--scenario", choices=("renewed", "revoked"), default="renewed")
    args = parser.parse_args(argv)
    with TemporaryDirectory() as folder:
        try:
            review(Path(folder), args.scenario == "revoked")
        except pw.WireError:
            sys.stdout.flush()
            print("Current correction group unavailable.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
