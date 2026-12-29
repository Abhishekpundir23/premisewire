"""Recover a missed East export report and show only an authorized current answer."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw

POLICY = pw.Policy("exports", {"qa": ("east.pass",), "audit": ("east.pass",)}, ())
UNAVAILABLE = "Current correction answer unavailable."


def encode(value):
    return pw.canonical(value).encode()


def approve(source, queue, before):
    request = "Review my East export report."

    def choices():
        return dict(
            scope="correction-choices", pin=source.journal("desk").pin, writer="qa", generation=1
        )

    def permission():
        return dict(
            scope="correction-write", pin=source.journal("desk").pin, writer="qa", generation=1
        )

    display = dict(writer="qa", view="all", latest=choices)
    menu = encode(pw.correction_choices(before, request, **display))
    queue.register("east", menu, before, request, **display)
    reply = encode(pw.answer_correction_choices(menu, before, request, "qa:1", **display))
    route = dict(conversation="east", stage="all")
    submission = encode(pw.correction_submission(reply, **route))
    saved = queue.submit(submission, before, request, "qa:1", **route, writer="qa", latest=choices)
    edit = pw.CorrectionEdit(
        **route,
        sequence=saved["sequence"],
        writer="qa",
        target="qa:1",
        request=request,
        replacement="east.pass",
        evidence="QA checked the final export log.",
    )
    access = dict(receiver="desk", latest=choices, permission=permission)
    data = encode(pw.preview_correction(source, queue, edit, **access))
    # This fictional writer explicitly approves the exact preview.
    pw.confirm_correction(source, queue, edit, data, approved=True, **access)
    return data, edit


def review(folder, *, revoked):
    path = folder / "source.sqlite"
    source = pw.Replica(path, POLICY)
    source.record("qa", "assert", "!east.pass", "QA read the preview log.")
    opening = source.journal("desk")
    queue = pw.CorrectionQueue.create(folder / "review.sqlite")
    review_id = pw.correction_queue_id(queue)
    data, edit = approve(source, queue, opening)
    closing = source.journal("desk")
    first, frame = opening.update(), closing.update(opening.pin)

    def reopen_reader():
        before = pw.Journal(POLICY, "desk").apply(first, target=opening.pin)
        return before, before.apply(frame, target=closing.pin)

    # The host reads the live pin independently of any frame the reader receives.
    allowed = True

    def latest():
        if not allowed:
            return None
        return dict(
            scope="correction-answer",
            receiver="desk",
            goal="east.pass",
            after=closing.pin,
            pin=source.journal("desk").pin,
            generation=3,
        )

    def answer(current):
        return pw.render_correction_answer(
            data, before, after, current, edit, review_id=review_id, generation=1, latest=latest
        )

    before, after = reopen_reader()
    initial = answer(after)
    print("QA corrected the East export from failed to passed.")
    print(initial)

    source.record("audit", "assert", "!east.pass", "Audit found a missing tile.")
    print("The reader missed an update.")
    try:
        answer(after)
    except pw.WireError:
        print(UNAVAILABLE)
    else:
        raise pw.WireError("Unexpected stale answer")

    print("Restarting and fetching the missing report.")
    source = pw.Replica(path, POLICY)
    before, after = reopen_reader()
    fresh = source.journal("desk")
    current = after.apply(fresh.update(after.pin), target=fresh.pin)
    if revoked:
        allowed = False
        print("The reader lost access.")
    else:
        try:
            current.apply(frame, target=closing.pin)
        except pw.WireError:
            print("The reader rejected a late copy of the earlier correction.")
        else:
            raise pw.WireError("Unexpected late delivery")
    print(answer(current))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--scenario", choices=("current", "revoked"), default="current")
    args = parser.parse_args(argv)
    with TemporaryDirectory() as folder:
        try:
            review(Path(folder), revoked=args.scenario == "revoked")
        except pw.WireError:
            sys.stdout.flush()
            print(UNAVAILABLE, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
