"""Build a standalone, read-only explorer from both frozen prediction archives."""

from premisewire import canonical
from premisewire.protocol import decode

from .checkers import conventional, replay
from .score import score
from .study import MODELS, ROOT, schedule


def _preview(trial, row):
    """Post-study illustration only. Replay subsets of known reference corrections."""
    labels = row["labels"]
    wrong = [i for i, label in enumerate(labels) if label != trial.labels[i]]
    if len(wrong) > 8:
        raise ValueError("preview is limited to eight differing labels")
    outcomes = []
    for mask in range(1 << len(wrong)):
        changed = labels.copy()
        for bit, index in enumerate(wrong):
            if mask & (1 << bit):
                changed[index] = trial.labels[index]
        args = (trial.policy, trial.reports, changed, trial.goal)
        outcome = replay(*args)
        if outcome != conventional(*args):
            raise ValueError("correction preview differs between checkers")
        outcomes.append(outcome)
    if outcomes[0] != row["replay"] or outcomes[-1] != trial.expected:
        raise ValueError("inconsistent replay endpoints")
    smallest = min(
        (i for i, label in enumerate(outcomes) if label == trial.expected), key=int.bit_count
    )
    return {"wrong": wrong, "outcomes": outcomes, "smallest": smallest}


def records():
    trials = schedule("primary")[1]
    cases = [
        {
            "id": t.name,
            "policy": t.policy.name,
            "goal": t.goal,
            "expected": t.expected,
            "reports": t.reports,
            "labels": t.labels,
        }
        for t in trials
    ]
    rules = {
        t.policy.name: [f"{r.head} <- {' & '.join(r.body)}" for r in t.policy.rules] for t in trials
    }
    runs = {}
    for size, model in MODELS.items():
        archive = decode((ROOT / f"results-{size}.json").read_bytes())
        if archive["model"] != model:
            raise ValueError("model differs from archive name")
        report = score(archive)
        runs[size] = {row["case"]: row for row in report["cases"]}
        for trial in trials:
            for order in ("primary", "rotated"):
                row = runs[size][trial.name][order]
                row["preview"] = _preview(trial, row)
    return {"cases": cases, "rules": rules, "runs": runs}


def render():
    template = (ROOT / "explorer.html").read_text(encoding="utf-8")
    payload = canonical(records()).replace("<", "\\u003c")
    return template.replace("__STUDY_DATA__", payload)


if __name__ == "__main__":
    print(render())
