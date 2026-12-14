"""Render the two scored request-routing archives as a standalone, offline study."""

from pathlib import Path

from experiments.scope.study import (
    ARMS,
    GLOSS,
    LABELS,
    LETTERS,
    MODELS,
    ORDERS,
    ROOT,
    questions,
    schedule,
)
from premisewire import canonical
from premisewire.pilot_report import _integrity


def _payload(reports):
    """Require the same frozen questions, menu positions and rule for both models."""
    if set(reports) != set(MODELS):
        raise ValueError("expected reports for both model sizes")
    source = {q.key: q for q in questions()}
    menus = {(t.question.key, t.order): list(t.options) for t in schedule() if t.arm == "typed"}
    rules = {}
    models = {}
    for size, report in reports.items():
        if report.get("model", MODELS[size]) != MODELS[size]:
            raise ValueError("model size differs from its checkpoint")
        rows = report["rows"]
        by_key = {r["key"]: r for r in rows}
        if len(rows) != len(source) or by_key.keys() != source.keys():
            raise ValueError("expected exactly one row for every scheduled request")
        models[size] = []
        for key, question in source.items():
            row = by_key[key]
            if any(row.get(k) != value for k, value in vars(question).items()):
                raise ValueError("question, expected answer or family differs from the schedule")
            if row.get("menus") != [menus[key, order] for order in ORDERS]:
                raise ValueError("menu order differs from the schedule")
            rule = row.get("rule")
            if rule not in LABELS or rules.setdefault(key, rule) != rule:
                raise ValueError("expected a consistent deterministic answer")
            for arm in ARMS:
                answers = row.get(arm)
                if (
                    not isinstance(answers, list)
                    or len(answers) != len(ORDERS)
                    or any(value not in LABELS for value in answers)
                ):
                    raise ValueError("expected four valid selections per request and prompt")
            fallback = rule if all(value == rule for value in row["typed"]) else "clarify"
            if row.get("safe") != fallback:
                raise ValueError("agreement fallback differs from the four typed choices and rule")
            models[size].append(
                {
                    **vars(question),
                    "rule": rule,
                    "safe": fallback,
                    "menus": row["menus"],
                    **{arm: row[arm] for arm in ARMS},
                }
            )
    return dict(models=models, gloss=GLOSS, letters=LETTERS)


def render(reports):
    """Include only the questions, menus and decisions needed for exploration."""
    page = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__SCOPE_DATA__", canonical(_payload(reports)).replace("<", "\\u003c"))


def main():
    from experiments.scope.score import load, score

    reports = {size: score(load(ROOT / f"results-{size}.json")) for size in MODELS}
    print(render(reports), end="")


if __name__ == "__main__":
    main()
