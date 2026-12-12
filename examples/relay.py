"""Two independent writers, one consumer, a conflict and a correction."""

from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import Replica, canonical, cursor, evaluate, packet, parse, receipt, verify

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
    ci.record("ci", "assert", "tests.pass", "Build 42, run 11")
    review.receive(canonical(packet(policy, ci.snapshot())), writers=["ci"])
    initial = receipt(policy, review.snapshot(), goal)
    print("CI reports", initial["status"])

    qa.record("qa", "assert", "!tests.pass", "Device check failed")
    checkpoint = cursor(policy, qa.snapshot())
    review.receive(canonical(packet(policy, qa.snapshot())), writers=["qa"])
    now = review.snapshot()
    result = evaluate(policy, now, goal)
    print("Disagreement", result["status"], result["frontier"])
    print("Receipt check", verify(policy, now, goal, initial))
    if result["status"] != "unknown" or verify(policy, now, goal, initial)["current"]:
        raise RuntimeError("disagreement did not invalidate the old decision")

    qa.record("qa", "retract", "qa:1", "Device checked build 41 in error")
    delta = canonical(packet(policy, qa.snapshot(), checkpoint))
    delivered = review.receive(delta, writers=["qa"])
    replayed = review.receive(delta, writers=["qa"])
    final = verify(policy, review.snapshot(), goal, initial)
    print("Correction", final["status"], "new events", delivered, "duplicates", replayed)
    if not final["current"] or (delivered, replayed) != (1, 0):
        raise RuntimeError("unexpected correction or duplicate delivery")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        demo(Path(directory))
