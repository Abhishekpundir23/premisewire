"""Keep one historical approval open while evidence and permissions change."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_answer_demo import POLICY, UNAVAILABLE, approve, encode


def review(root, *, revoked):
    source = pw.Replica(root / "exports.db", POLICY)
    source.record("qa", "assert", "!east.pass", "QA saw the preview.")
    before = source.journal("desk")
    queue = pw.CorrectionQueue.create(root / "review.db")
    data, edit = approve(source, queue, before)
    after = source.journal("desk")
    approved_pin = after.pin
    # The host separately authorizes storage and retrieval of this journal.
    local = pw.JournalStore(root / "desk.db", POLICY, "desk")
    local.apply(after.update(), target=approved_pin)
    publisher = pw.Replica(source.path, POLICY)
    display = 1

    with (
        pw.prepare_correction(
            data, before, after, edit, review_id=pw.correction_queue_id(queue), generation=1
        ) as reader,
        pw.observe_replica(source, "desk", opening=approved_pin) as observer,
    ):
        # Keep the approved pin in the host grant. The reader needs neither history again.
        del data, before, after, edit

        def latest():
            if display is None:
                return None
            return dict(
                scope="correction-answer",
                receiver="desk",
                goal="east.pass",
                after=approved_pin,
                pin=observer.pin(),
                generation=display,
            )

        print("QA approved the corrected East export report.")
        print(reader.render(local.read(), latest=latest))
        publisher.record("audit", "assert", "!east.pass", "Audit found a missing tile.")
        try:
            reader.render(local.read(), latest=latest)
        except pw.WireError:
            print("A newer report exists. The previous answer was withheld.")
        else:
            raise pw.WireError("Unexpected display")
        answer = reader.refresh(local, latest=latest, fetch=observer.fetch)
        current = local.read()
        print(reader.render(current, latest=latest))
        display = None if revoked else 2
        if display is not None:
            try:
                reader.verify(encode(answer), current, latest=latest)
            except pw.WireError:
                print("Access renewed. The previous receipt was rejected.")
            else:
                raise pw.WireError("Unexpected receipt")
        print(reader.render(current, latest=latest))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--scenario", choices=("renewed", "revoked"), default="renewed")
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
