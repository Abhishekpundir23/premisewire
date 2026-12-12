"""Two producers and a reviewer. Retry a missed correction after a restart."""

from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import Replica, WireError, cursor, evaluate, parse, receipt, verify

SOURCE = """wire 1 build.42
source ci tests.pass
source qa tests.pass
rule ship release.ready <- tests.pass
rule hold !release.ready <- !tests.pass
"""


def demo(root: Path):
    policy, _ = parse(SOURCE)
    ci, qa, review = (Replica(root / f"{agent}.db", policy) for agent in ("ci", "qa", "review"))
    goal = "release.ready"

    def deliver(sender, writer):
        frame = sender.retry("review") or sender.prepare("review")
        if frame is None:
            return
        # An authenticated transport would carry frame and ack between peers.
        ack = review.receive_ack(frame, writers={writer})
        if not sender.confirm("review", ack):
            raise RuntimeError("unexpected reply to the current offer")

    ci.record("ci", "assert", "tests.pass", "Build 42, run 11")
    deliver(ci, "ci")
    initial = receipt(policy, review.snapshot(), goal)
    print("CI reports", initial["status"])

    qa.record("qa", "assert", "!tests.pass", "Device check failed")
    deliver(qa, "qa")
    now = review.snapshot()
    result = evaluate(policy, now, goal)
    print("Disagreement", result["status"], result["frontier"])
    if result["status"] != "unknown" or verify(policy, now, goal, initial)["current"]:
        raise RuntimeError("disagreement did not invalidate the old decision")

    qa.record("qa", "retract", "qa:1", "Device checked build 41 in error")
    # A control message reaches the reviewer, but the correction itself is lost.
    announced = cursor(policy, qa.snapshot())
    qa.prepare("review")
    try:
        review.snapshot(require=announced)
    except WireError as exc:
        print("Waiting for correction", exc)
    else:
        raise RuntimeError("receiver accepted a snapshot missing a known update")

    qa = Replica(root / "qa.db", policy)
    pending = qa.retry("review")
    if pending is None:
        raise RuntimeError("missing pending correction")
    review.receive_ack(pending, writers={"qa"})  # The acknowledgment is lost.
    deliver(qa, "qa")  # Redelivery is idempotent.
    restored = review.snapshot(require=announced)
    final = verify(policy, restored, goal, initial)
    print("After retry", final["status"], "events", len(restored))
    if not final["current"] or len(restored) != 3 or qa.prepare("review") is not None:
        raise RuntimeError("unexpected correction or duplicate delivery")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        demo(Path(directory))
