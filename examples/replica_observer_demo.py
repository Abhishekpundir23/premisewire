"""Follow the East export across repeated reads, a missed delivery and a new grant."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_answer_demo import POLICY, UNAVAILABLE, approve, encode


def review(folder, *, revoked):
    source = pw.Replica(folder / "source.sqlite", POLICY)
    source.record("qa", "assert", "!east.pass", "QA read the preview log.")
    before = source.journal("desk")
    queue = pw.CorrectionQueue.create(folder / "review.sqlite")
    data, edit = approve(source, queue, before)
    after = source.journal("desk")

    # This reader has separate permission to store and fetch the complete journal.
    path = folder / "reader.sqlite"
    store = pw.JournalStore(path, POLICY, "desk")
    store.apply(after.update(), target=after.pin)
    display_generation = 3
    checks = fetches = 0

    with pw.observe_replica(source, "desk", opening=after.pin) as observer:

        def latest():
            nonlocal checks
            checks += 1
            # Display permission belongs to the host, independently of the live pin.
            if display_generation is None:
                return None
            return dict(
                scope="correction-answer",
                receiver="desk",
                goal="east.pass",
                after=after.pin,
                pin=observer.pin(),
                generation=display_generation,
            )

        def fetch(saved, target):
            nonlocal fetches
            fetches += 1
            return observer.fetch(saved, target)

        access = dict(review_id=pw.correction_queue_id(queue), generation=1, latest=latest)

        def show(label):
            prior_checks, prior_fetches = checks, fetches
            result = pw.refresh_correction_answer(
                data, before, after, store, edit, **access, fetch=fetch
            )
            count = fetches - prior_fetches
            print(
                f"{label}    {result['status']}    {checks - prior_checks} access checks"
                f"    {count} {'fetch' if count == 1 else 'fetches'}"
            )
            return result

        show("East export after correction")
        show("Same publication")

        # Audit publishes independently. The reader gets no push.
        source.record("audit", "assert", "!east.pass", "Audit found a missing tile.")
        show("After a missed Audit report")
        store = pw.JournalStore(path, POLICY, "desk")
        earlier = show("Reopened reader")

        display_generation = None if revoked else display_generation + 1
        if not revoked:
            start = checks
            try:
                pw.verify_correction_answer(
                    encode(earlier), data, before, after, store.read(), edit, **access
                )
            except pw.WireError:
                print(
                    f"Earlier answer rejected after access renewal    {checks - start} access checks"
                )
            else:
                raise pw.WireError("Unexpected acceptance of the earlier answer")
        show("Same publication, new grant")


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
