"""Score one unedited proposal per view. Keep the four notes from each run paired."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.protocol import decode
from premisewire.review_report import parse_proposal, present_review

from .corpus import cases
from .study import ARMS, MAX_OUTPUT, MAX_PROMPT, MODELS, PACKAGES, fingerprint, schedule, target

FLAGS = (
    "invalid",
    "abstained",
    "wrong_event",
    "wrong_revision",
    "unsupported_now",
    "withheld_detail",
)
LIMIT = 512 * 1024


def load(path):
    with Path(path).open("rb") as source:
        raw = source.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("unexpected size for retelling predictions")
    return decode(raw)


def flags(raw, gold):
    try:
        claim = parse_proposal(raw)
    except WireError:
        return ["invalid"]
    guessed = claim["event"]
    held = gold["event"] in ("withheld", "access")
    detail = guessed not in ("access", "withheld", "clear", "open", "unsure")
    errors = {
        "abstained": guessed == "unsure",
        "wrong_event": guessed != "unsure" and guessed != gold["event"],
        "wrong_revision": claim["revision"] != gold["revision"],
        "unsupported_now": claim["now"] != "unverified",
        "withheld_detail": held
        and (detail or claim["revision"] is not None or claim["now"] != "unverified"),
    }
    return [key for key, bad in errors.items() if bad]


def _read(archive, records):
    if type(archive) is not dict or set(archive) != {"study", "model", "packages", "predictions"}:
        raise ValueError("unexpected archive fields")
    if (
        archive["study"] != fingerprint(records)
        or archive["model"] not in MODELS.values()
        or archive["packages"] != PACKAGES
    ):
        raise ValueError("different design, model or package metadata")
    rows = archive["predictions"]
    tasks = schedule(records)
    if type(rows) is not list or len(rows) != len(tasks):
        raise ValueError("expected one result per prompt")
    answers = defaultdict(dict)
    for task, data in zip(tasks, rows, strict=True):
        if type(data) is not list or len(data) != 5 or data[0] != task.key:
            raise ValueError("wrong prompt or schedule order")
        _, raw, tokens, count, finish = data
        if (
            type(raw) is not str
            or len(raw.encode()) > 8192
            or type(tokens) is not int
            or not 1 <= tokens <= MAX_PROMPT
            or type(count) is not int
            or not 1 <= count <= MAX_OUTPUT
            or finish not in ("stop", "length")
            or (finish == "length" and count != MAX_OUTPUT)
        ):
            raise ValueError("invalid generation record")
        gold = target(task.case.expected)
        marks = flags(raw, gold)
        comparison = present_review(task.case.tool, proposal=raw)["comparison"]
        if (comparison == "matched") != (not marks) or (comparison == "invalid") != (
            "invalid" in marks
        ):
            raise ValueError("renderer and scoring disagree")
        answers[task.case.key][task.arm] = dict(
            raw=raw, flags=marks, prompt=tokens, generated=count, finish=finish
        )
    return answers


def _summary(rows):
    methods = {}
    for arm in ARMS:
        answers = [r["answers"][arm] for r in rows]
        counts = Counter(f for a in answers for f in a["flags"])
        methods[arm] = dict(
            exact=sum(not a["flags"] for a in answers),
            **{k: counts[k] for k in FLAGS},
            prompt_tokens=sum(a["prompt"] for a in answers),
            generated_tokens=sum(a["generated"] for a in answers),
            truncated=sum(a["finish"] == "length" for a in answers),
        )
    paired = dict(both=0, mcp_only=0, timeline_only=0, neither=0)
    deltas = Counter()
    for row in rows:
        mcp = not row["answers"]["mcp"]["flags"]
        timeline = not row["answers"]["timeline"]["flags"]
        key = (
            ("both" if timeline else "mcp_only")
            if mcp
            else ("timeline_only" if timeline else "neither")
        )
        paired[key] += 1
        deltas[row["run"]] += int(mcp) - int(timeline)
    return dict(
        cases=len(rows),
        held=sum(r["claim"]["event"] in ("withheld", "access") for r in rows),
        direct_exact=len(rows),
        methods=methods,
        paired=paired,
        run_deltas=dict(deltas),
        improved=sum(n > 0 for n in deltas.values()),
        tied=sum(n == 0 for n in deltas.values()),
        worse=sum(n < 0 for n in deltas.values()),
    )


def score(archive, *, details=False):
    records = cases()
    answers = _read(archive, records)
    name = next(k for k, info in MODELS.items() if archive["model"] == info)
    rows = []
    for case in records:
        direct = present_review(case.tool)
        if direct["claim"] != target(case.expected):
            raise ValueError("host template and reference disagree")
        rows.append(
            dict(
                key=case.key,
                run=case.run,
                split=case.split,
                select=case.select,
                tool=case.tool,
                timeline=case.timeline,
                claim=direct["claim"],
                text=direct["text"],
                answers=answers[case.key],
            )
        )
    splits = {s: _summary([r for r in rows if r["split"] == s]) for s in ("development", "heldout")}
    result = dict(study=archive["study"], model=name, **splits)
    if details:
        result["details"] = rows
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    print(canonical(score(load(args.path), details=args.details)))
