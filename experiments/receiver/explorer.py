"""Build a standalone receiver report from the two validated archives."""

from pathlib import Path

from premisewire import canonical
from premisewire.protocol import decode

from .score import score
from .study import ARMS, MODELS, ROTATIONS, questions, schedule

ROOT = Path(__file__).parent


def _read(size):
    return decode((ROOT / f"results-{size}.json").read_bytes())


def records():
    runs = {}
    for size, model in MODELS.items():
        archive = _read(size)
        if not isinstance(archive, dict) or archive.get("model") != model:
            raise ValueError("model differs from archive name")
        report = score(archive)
        report["cases"] = {row["case"]: row for row in report["cases"]}
        runs[size] = report

    qs = questions()
    cases = [
        {
            "id": q.key,
            "workflow": q.workflow,
            "target": q.target,
            "expected": q.expected,
            "status": q.status,
            "followup": q.deterministic,
            "conventional": q.conventional,
            "records": q.records,
        }
        for q in qs
    ]
    # Store the exact prompt once per unique prefix and menu, instead of embedding
    # six copies of each input. Check every reconstruction against the schedule.
    prefixes = {}
    menus = {}
    lookup = {q.key: q for q in qs}
    for task in schedule(qs):
        q = lookup[task.case]
        record = q.records[task.arm]
        start, _, end = task.text.partition(record)
        prefix = prefixes.setdefault(q.target, start)
        menu = menus.setdefault(task.rotation, end)
        if prefix + record + menu != task.text:
            raise ValueError("unexpected receiver prompt framing")
    return {
        "arms": list(ARMS),
        "cases": cases,
        "runs": runs,
        "prefixes": prefixes,
        "menus": [menus[r] for r in ROTATIONS],
    }


def render():
    template = (ROOT / "explorer.html").read_text(encoding="utf-8")
    payload = canonical(records()).replace("<", "\\u003c")
    return template.replace("__STUDY_DATA__", payload)


if __name__ == "__main__":
    print(render())
