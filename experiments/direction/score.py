"""Score both directions together, with key order and receipt controls reported separately."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from premisewire import canonical
from premisewire.protocol import decode

from .corpus import cases
from .study import ARMS, MAX_OUTPUT, MAX_PROMPT, MODELS, PACKAGES, fingerprint, schedule

LIMIT = 512 * 1024
OUTCOMES = ("correct", "source", "other", "invalid")
LABELS = {"status": ("supported", "refuted", "unknown"), "receipt_current": ("true", "false")}


def load(path):
    with Path(path).open("rb") as source:
        data = source.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("oversize direction archive")
    return decode(data)


def outcome(case, raw):
    answer = raw.strip(" \t\r\n")
    if answer not in LABELS[case.field]:
        return "invalid"
    if answer == str(case.after).lower():
        return "correct"
    if answer == str(case.before).lower():
        return "source"
    return "other"


def _read(archive, records):
    if type(archive) is not dict or archive.keys() != {"study", "model", "packages", "predictions"}:
        raise ValueError("unexpected direction archive fields")
    if (
        archive["study"] != fingerprint(records)
        or archive["model"] not in MODELS.values()
        or archive["packages"] != PACKAGES
    ):
        raise ValueError("wrong design, checkpoint or packages")
    tasks = schedule(records)
    predictions = archive["predictions"]
    if type(predictions) is not list or len(predictions) != len(tasks):
        raise ValueError("expected a response for every prompt")
    answers = defaultdict(dict)
    for task, row in zip(tasks, predictions, strict=True):
        if type(row) is not list or len(row) != 5 or row[0] != task.key:
            raise ValueError("wrong prompt binding or schedule")
        _, raw, inputs, generated, finish = row
        if (
            type(raw) is not str
            or len(raw.encode()) > 4096
            or type(inputs) is not int
            or not 1 <= inputs <= MAX_PROMPT
            or type(generated) is not int
            or not 1 <= generated <= MAX_OUTPUT
            or finish not in ("stop", "length")
            or (finish == "length" and generated != MAX_OUTPUT)
        ):
            raise ValueError("invalid generation record")
        answers[task.case.key][task.arm] = dict(
            record=task.wire,
            raw=raw,
            outcome=outcome(task.case, raw),
            inputs=inputs,
            generated=generated,
            finish=finish,
        )
    return answers


def _counts(rows, arm):
    answers = [row["answers"][arm] for row in rows]
    counts = Counter(a["outcome"] for a in answers)
    return dict(
        **{key: counts[key] for key in OUTCOMES},
        inputs=sum(a["inputs"] for a in answers),
        generated=sum(a["generated"] for a in answers),
        truncated=sum(a["finish"] == "length" for a in answers),
    )


def _paired(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["pair"]].append(row)
    methods = {arm: _counts(rows, arm) for arm in ARMS}
    comparison = Counter()
    for group in groups.values():
        first, second = group
        if (
            first["field"] != second["field"]
            or first["before"] != second["after"]
            or first["after"] != second["before"]
        ):
            raise ValueError("expected matched reversals")
        correct = {}
        for arm in ARMS:
            outcomes = [r["answers"][arm]["outcome"] for r in group]
            correct[arm] = outcomes == ["correct", "correct"]
            metrics = methods[arm]
            metrics["both"] = metrics.get("both", 0) + correct[arm]
        pair = correct["pair"]
        named = correct["named"] and correct["reordered"]
        comparison[
            ("both" if named else "pair_only") if pair else ("named_only" if named else "neither")
        ] += 1
    matched = {key: comparison[key] for key in ("both", "pair_only", "named_only", "neither")}
    return dict(
        pairs=len(groups),
        methods=methods,
        matched=matched,
        both_orders=matched["both"] + matched["named_only"],
        order_flips=sum(
            (r["answers"]["named"]["outcome"] == "correct")
            != (r["answers"]["reordered"]["outcome"] == "correct")
            for r in rows
        ),
    )


def _split(rows):
    status = [r for r in rows if r["field"] == "status"]
    receipts = [r for r in rows if r["field"] == "receipt_current"]
    return dict(
        status=_paired(status),
        receipts=_paired(receipts),
        expiries={
            arm: _counts([r for r in receipts if not r["counterfactual"]], arm) for arm in ARMS
        },
        mirrors={arm: _counts([r for r in receipts if r["counterfactual"]], arm) for arm in ARMS},
    )


def score(archive, *, details=False):
    records = cases()
    answers = _read(archive, records)
    model = next(k for k, v in MODELS.items() if v == archive["model"])
    rows = [
        dict(
            key=c.key,
            pair=c.pair,
            split=c.split,
            row=c.row,
            field=c.field,
            before=c.before,
            after=c.after,
            counterfactual=c.counterfactual,
            answers=answers[c.key],
        )
        for c in records
    ]
    report = dict(model=model, study=archive["study"])
    for split in ("development", "heldout"):
        report[split] = _split([r for r in rows if r["split"] == split])
    if details:
        report["details"] = rows
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    print(canonical(score(load(args.path), details=args.details)))
