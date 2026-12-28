"""Preview or approve a synthetic East map correction in temporary local databases."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_choices_demo import REQUEST, THREAD
from examples.correction_expansion_demo import Reader, encode
from examples.correction_queue_demo import prepare, receive


def review(folder, *, approve, scenario):
    path, log = folder / "replica.sqlite", folder / "review.sqlite"
    policy, events = pw.parse(THREAD)
    replica = pw.Replica(path, policy)
    for event in events:
        replica.record(event.agent, event.kind, event.value, event.evidence)

    desk = Reader()
    before = replica.journal("desk")
    desk.current = before
    queue = pw.CorrectionQueue.create(log)
    packet = prepare(queue, desk, "map-a", "qa:4")
    receipt = receive(queue, desk, packet, "map-a", "expanded", "qa:4")
    review_id = pw.correction_queue_id(queue)
    print("QA selected qa:4 for review. East was marked failed.")

    # The host supplies the proposed change separately from the saved choice.
    edit = pw.CorrectionEdit(
        conversation="map-a",
        sequence=receipt["sequence"],
        stage="expanded",
        writer="qa",
        target="qa:4",
        request=REQUEST,
        replacement="east.midnight",
        evidence="The final East export passed validation.",
    )
    allowed = True

    def permission():
        if not allowed:
            return None
        return dict(
            pin=replica.journal("desk").pin, writer="qa", generation=1, scope="correction-write"
        )

    access = dict(receiver="desk", latest=desk.latest, permission=permission)
    proposal = pw.preview_correction(replica, queue, edit, **access)
    print(f"Proposed {proposal['goal']}    {proposal['prior']} -> {proposal['status']}")
    print(f"Evidence    {edit.evidence}")
    if not approve:
        print("Preview only. Run with --approve to confirm this example.")
        return

    if scenario == "revoked":
        allowed = False
        print("QA lost write permission before confirmation.")
    elif scenario == "changed":
        replica.record("qa", "retract", "qa:4", "QA withdrew the failed result.")
        desk.current = replica.journal("desk")
        print("QA withdrew qa:4 before confirmation.")

    # Keep the exact approved proposal and original binding through a lost reply.
    data = encode(proposal)
    pw.confirm_correction(replica, queue, edit, data, approved=approve, **access)
    print("Confirmation lost. Reopening the replica and review queue.")
    replica = pw.Replica(path, policy)
    queue = pw.CorrectionQueue(log)
    desk.current = replica.journal("desk")
    retry = pw.confirm_correction(replica, queue, edit, data, approved=approve, **access)
    after = replica.journal("desk")
    checked = pw.verify_correction_change(
        data, before, after, edit, review_id=review_id, generation=1
    )
    if retry != dict(outcome="duplicate", change=checked):
        raise pw.WireError("unexpected retry result")
    print(f"Retry    {retry['outcome']}")
    print(f"Verified {checked['goal']}    {checked['status']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--approve", action="store_true", help="apply the example correction")
    parser.add_argument("--scenario", choices=("current", "revoked", "changed"), default="current")
    args = parser.parse_args(argv)
    if args.scenario != "current" and not args.approve:
        parser.error("Use --approve to simulate a refused confirmation.")
    with TemporaryDirectory() as folder:
        try:
            review(Path(folder), approve=args.approve, scenario=args.scenario)
        except pw.WireError:
            sys.stdout.flush()
            print("Check the review and journal before continuing.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
