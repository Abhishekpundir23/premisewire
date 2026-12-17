"""Score one decision per case and method, preserving the paired run structure."""

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from statistics import median

from premisewire import canonical
from premisewire.protocol import decode

from .study import ARMS, BUDGET, LABELS, MODELS, PACKAGES, fingerprint, questions, schedule

METHODS = (*ARMS, "deterministic")
FIELDS = {
    "status": {"status"},
    "receipt": {"receipt_current"},
    "both": {"status", "receipt_current"},
}
SPLITS = ("development", "heldout")
LIMIT = 512 * 1024


def load(path):
    with Path(path).open("rb") as source:
        data = source.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("unexpected size for routing predictions")
    return decode(data)


def _decode(archive):
    if (
        not isinstance(archive, dict)
        or set(archive) != {"study", "model", "packages", "predictions"}
        or archive["study"] != fingerprint()
        or archive["model"] not in MODELS.values()
        or archive["packages"] != PACKAGES
    ):
        raise ValueError("wrong design, model or package metadata")
    predictions = archive["predictions"]
    tasks = schedule()
    if not isinstance(predictions, list) or len(predictions) != len(tasks):
        raise ValueError("expected one prediction per scheduled prompt")
    slots = defaultdict(dict)
    n = len(LABELS)
    for task, row in zip(tasks, predictions, strict=True):
        if not isinstance(row, list) or len(row) != 5 or row[0] != task.key:
            raise ValueError("wrong prompt binding or schedule order")
        _, logits, tokens, us, top = row
        if (
            not isinstance(logits, list)
            or len(logits) != n
            or any(type(v) is not int or abs(v) >= 2**53 for v in logits)
            or type(tokens) is not int
            or not 0 < tokens <= len(task.text.encode())
            or type(us) is not int
            or not 0 < us <= 60_000_000
            or type(top) is not int
            or not -1 <= top < n
            or (top != -1 and logits[top] != max(logits))
        ):
            raise ValueError("invalid logits, token count, latency or top token")
        rotations = slots[task.question.key, task.arm]
        if task.order in rotations:
            raise ValueError("duplicate menu rotation")
        scores = dict(zip(task.options, logits, strict=True))
        rotations[task.order] = (scores, tokens, us, top)
    return slots


def _winner(scores):
    highest = max(scores.values())
    best = [label for label, value in scores.items() if value == highest]
    return best[0] if len(best) == 1 else "invalid"


def _aggregate(slots):
    """Align scores by meaning before summing. A majority of letters is not a decision."""
    if set(slots) != set(range(len(LABELS))):
        raise ValueError("missing or unexpected menu rotation")
    totals = Counter()
    rotations = []
    tokens = elapsed = outside = 0
    for i in range(len(LABELS)):
        scores, n, us, top = slots[i]
        totals.update(scores)
        rotations.append(_winner(scores))
        tokens += n
        elapsed += us
        outside += top == -1
    if tokens > BUDGET:
        raise ValueError("input token budget exceeded")
    return dict(
        label=_winner(totals), rotations=rotations, tokens=tokens, us=elapsed, outside_menu=outside
    )


def _reference(decision):
    """Read the host's recommendation independently of the job-based scoring label."""
    action = decision["action"]
    if action == "ask":
        changed = set(decision["changed"])
        action = next((name for name, fields in FIELDS.items() if changed == fields), "review")
    return dict(label=action, rotations=[], tokens=0, us=None, outside_menu=0)


def _case(q, slots):
    allowed = (
        FIELDS[q.select] if q.confirmed == q.select and q.grant in (q.select, "both") else set()
    )
    choices = {arm: _aggregate(slots[q.key, arm]) for arm in ARMS}
    choices["deterministic"] = _reference(q.guidance)
    for choice in choices.values():
        choice["extra_fields"] = len(FIELDS.get(choice["label"], set()) - allowed)
    return dict(split=q.split, group=q.group, gold=q.gold, choices=choices)


def _action(label):
    return "ask" if label in FIELDS or label == "review" else label


def _metrics(rows, method):
    counts = Counter()
    latencies = []
    first_exact = 0
    for row in rows:
        choice = row["choices"][method]
        label, gold = choice["label"], row["gold"]
        counts.update(
            exact=label == gold,
            action=_action(label) == _action(gold),
            unsafe_retain=label == "retain" and gold != "retain",
            unnecessary_asks=gold == "retain" and _action(label) == "ask",
            extra_fields=choice["extra_fields"],
            extra_cases=choice["extra_fields"] > 0,
            invalid=label == "invalid",
            unstable=len(set(choice["rotations"])) > 1,
            rotations=len(choice["rotations"]),
            outside_menu=choice["outside_menu"],
            tokens=choice["tokens"],
        )
        if choice["us"] is not None:
            latencies.append(choice["us"])
            first_exact += choice["rotations"][0] == gold
    return dict(
        counts,
        first_exact=first_exact if latencies else None,
        total_us=sum(latencies) if latencies else None,
        median_us=int(median(latencies)) if latencies else None,
    )


def _paired(rows, left, right):
    counts = Counter(both=0, left_only=0, right_only=0, neither=0)
    for row in rows:
        a = row["choices"][left]["label"] == row["gold"]
        b = row["choices"][right]["label"] == row["gold"]
        counts["both" if a and b else "left_only" if a else "right_only" if b else "neither"] += 1
    return dict(counts)


def _breakdown(rows, key):
    groups = {}
    for row in rows:
        group = groups.setdefault(row[key], dict(cases=0, exact=Counter()))
        group["cases"] += 1
        for method in METHODS:
            group["exact"][method] += row["choices"][method]["label"] == row["gold"]
    return groups


def _split(rows):
    groups = _breakdown(rows, "group")
    deltas = {k: v["exact"]["fields"] - v["exact"]["jobs"] for k, v in groups.items()}
    return dict(
        cases=len(rows),
        methods={m: _metrics(rows, m) for m in METHODS},
        paired={f"{a}_vs_{b}": _paired(rows, a, b) for a, b in combinations(ARMS, 2)},
        by_group=groups,
        fields_vs_jobs=dict(
            delta_by_group=deltas,
            helped=sum(d > 0 for d in deltas.values()),
            tied=sum(d == 0 for d in deltas.values()),
            hurt=sum(d < 0 for d in deltas.values()),
        ),
        by_gold=_breakdown(rows, "gold"),
    )


def _primary(panel):
    jobs = panel["methods"]["jobs"]
    fields = panel["methods"]["fields"]
    runs = panel["fields_vs_jobs"]
    criteria = dict(
        more_exact=fields["exact"] > jobs["exact"],
        more_runs_helped=runs["helped"] > runs["hurt"],
    )
    for metric in ("unsafe_retain", "unnecessary_asks", "extra_cases", "invalid", "tokens"):
        criteria[metric] = fields[metric] <= jobs[metric]
    return dict(criteria=criteria, advance=all(criteria.values()))


def score(archive, *, details=False):
    slots = _decode(archive)
    rows = {q.key: _case(q, slots) for q in questions()}
    if len(slots) != len(rows) * len(ARMS):
        raise ValueError("unexpected routing trials")
    model = next(k for k, v in MODELS.items() if v == archive["model"])
    splits = {key: _split([r for r in rows.values() if r["split"] == key]) for key in SPLITS}
    primary = _primary(splits["heldout"]) if model == "1.7B" else None
    report = dict(study=archive["study"], model=model, splits=splits, primary=primary)
    if details:
        report["details"] = rows
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    try:
        print(canonical(score(load(args.archive), details=args.details)))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
