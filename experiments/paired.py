"""Compare two release checkers using the same frozen predictions, with no inference."""

import json
from collections.abc import Iterable
from pathlib import Path

from experiments.local_trial import PARAPHRASES, REPORTS, WITHDRAW, cases, combined, expected
from premisewire import parse
from premisewire.studio import sample


def dictionary_release(predictions: Iterable[tuple[str, str]]) -> str:
    """Handwritten checker for this one policy and the trial's per-writer withdrawals."""
    active = {"ci": [], "qa": [], "reviewer": [], "builder": []}
    for writer, label in predictions:
        if label in ("A", "B"):
            active[writer].append(label)
        elif label == "C" and active[writer]:
            active[writer].pop()
        else:
            return "invalid"

    # A disputed condition can neither authorize nor block the release on its own.
    conditions = (
        set(active["ci"] + active["qa"]),
        set(active["reviewer"]),
        set(active["builder"]),
    )
    if {"B"} in conditions:
        return "refuted"
    if all(votes == {"A"} for votes in conditions):
        return "supported"
    return "unknown"


def compare(policy, corpus, cached_labels):
    labels = {(writer, text): label for writer, text, label in cached_labels}
    if len(labels) != len(cached_labels):
        raise ValueError("duplicate cached prediction")
    scores = {
        name: {"correct": 0, "invalid": 0, "false_supported": 0}
        for name in ("premisewire", "dictionary")
    }
    disagreements = []
    count = 0
    for pattern, withdraw in cases():
        notes = [
            (writer, corpus[writer][1 if sign == "+" else 2])
            for writer, sign in zip(REPORTS, pattern, strict=True)
            if sign != "0"
        ]
        if withdraw:
            notes.append((withdraw, WITHDRAW))

        verdicts = {
            "premisewire": combined(policy, notes, labels),
            "dictionary": dictionary_release(
                (writer, labels[writer, text]) for writer, text in notes
            ),
        }
        truth = expected(pattern, withdraw)
        for name, verdict in verdicts.items():
            scores[name]["correct"] += verdict == truth
            scores[name]["invalid"] += verdict == "invalid"
            scores[name]["false_supported"] += verdict == "supported" and truth != "supported"
        if verdicts["premisewire"] != verdicts["dictionary"]:
            disagreements.append(
                {"pattern": pattern, "withdraw": withdraw, "expected": truth, **verdicts}
            )
        count += 1
    return {"pairs": count, **scores, "disagreements": disagreements}


def run():
    policy, _ = parse(sample("release"))
    groups = []
    for name, corpus in (("initial", REPORTS), ("paraphrases", PARAPHRASES)):
        data = json.loads(Path(__file__).with_name(f"{name}.json").read_text(encoding="utf-8"))
        for key in ("labels", "typed_labels"):
            groups.append(
                {"corpus": name, "predictions": key, **compare(policy, corpus, data[key])}
            )
    return {
        "pairs": sum(group["pairs"] for group in groups),
        "disagreements": sum(len(group["disagreements"]) for group in groups),
        "groups": groups,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
