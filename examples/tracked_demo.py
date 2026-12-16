"""A passing rerun reaches the observer just as the original receipt is being checked."""

from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire.clarify import clarification_reply
from premisewire.pilot_demo import demo_plan
from premisewire.tracked import TrackedTurnStore


def demo(path):
    cases = {c["id"]: c for c in demo_plan()["cases"]}
    earlier, later = cases["run-02-1"], cases["run-02-2"]
    baseline, opening, rerun = earlier["before"], earlier["after"], later["after"]
    observer = TrackedTurnStore.create(path, clock=lambda: 100)
    worker = TrackedTurnStore(path, clock=lambda: 100)

    def publish(revision, capture):
        observer.publish(case_id="release", revision=revision, fingerprint=capture["fingerprint"])

    def check(turn, revision, capture, latest):
        question = observer.issue(
            session="desk",
            turn=turn,
            case_id="release",
            revision=revision,
            baseline=baseline["fingerprint"],
            observed=capture["fingerprint"],
            anchor="receipt",
            mode="direct",
            grant="receipt",
            expires_at=200,
        )
        return worker.finish(
            clarification_reply(question, "receipt"),
            session="desk",
            turn=turn,
            confirmed="receipt",
            load=lambda: (baseline, capture),
            latest=latest,
        )

    print("1. The checks pass. Can the reviewer cite the earlier receipt?")
    publish(1, opening)
    previous = check("before", 1, opening, lambda: opening["fingerprint"])
    if previous != {"outcome": "answered", "answer": {"receipt_current": True}}:
        raise RuntimeError("Expected a current original receipt")
    print("2. Yes. Another reviewer starts the same check at revision 1.")

    def update_after_sample():
        # The live reader has already sampled the fingerprint. The observer
        # commits a newer publication before this worker can save its result.
        sampled = opening["fingerprint"]
        publish(2, rerun)
        print("3. A passing rerun arrives between the last observation and the write.")
        return sampled

    held = check("during", 1, opening, update_after_sample)
    if held != {"outcome": "superseded", "answer": None}:
        raise RuntimeError("Expected the worker to withhold the earlier receipt")
    print("4. The second answer is withheld. The earlier decision stays on record.")
    historical = observer.status(session="desk", turn="before")
    if (historical["state"], historical["publication"]) != ("answered", "superseded"):
        raise RuntimeError("Expected a historical answer and a newer publication")
    fresh = check("after", 2, rerun, lambda: rerun["fingerprint"])
    if fresh != {"outcome": "answered", "answer": {"receipt_current": False}}:
        raise RuntimeError("Expected the original receipt to be out of date")
    print("5. After fresh confirmation, the answer is no. The tests pass on new evidence.")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        demo(Path(folder) / "tracked.db")
