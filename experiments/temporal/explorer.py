"""Render the verified temporal study as one self-contained offline page."""

from pathlib import Path

from premisewire import canonical

_ARMS = ("json", "prose", "explicit")
_TASKS = ("historical", "current")
_CHOICES = {"rely", "refresh", "reject", "wait", "abstain"}


def render(data):
    """Require complete pairs so filters cannot silently change the denominators."""
    cases = data["cases"]
    keys = {case["key"] for case in cases}
    if not cases or len(keys) != len(cases) or not data["models"]:
        raise ValueError("expected unique cases and at least one model")
    for predictions in data["models"].values():
        if predictions.keys() != keys:
            raise ValueError("model predictions must cover the same cases")
        for case in cases:
            for task in _TASKS:
                if case[task] not in _CHOICES - {"abstain"}:
                    raise ValueError("unknown expected decision")
                row = predictions[case["key"]][task]
                for arm in _ARMS:
                    choices = row.get(arm)
                    if (
                        not isinstance(choices, list)
                        or len(choices) != 5
                        or not all(value in _CHOICES for value in choices)
                    ):
                        raise ValueError("expected five paired choices per input and question")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    return template.replace("__STUDY_DATA__", canonical(data).replace("<", "\\u003c"))


if __name__ == "__main__":
    from .dashboard import payload

    print(render(payload()))
