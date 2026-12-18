"""Check each unedited reply through the corresponding receiving host."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.protocol import decode
from premisewire.review_refs import resolve_review_refs, review_values

from .corpus import FIELDS, cases, desk
from .study import ARMS, MAX_OUTPUT, MAX_PROMPT, MODELS, PACKAGES, fingerprint, schedule

LIMIT = 512 * 1024


def load(path):
    with Path(path).open("rb") as source:
        data = source.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("oversize menu archive")
    return decode(data)


def receive(task, raw, host):
    """Only an exact local menu member may expand to a reference."""
    selected = [task.case.slot(task.target)]
    if task.arm == "literal":
        current = review_values(selected, **host)
        return current if raw.removesuffix("\n") == canonical([current[0]["after"]]) else None
    if task.arm == "alias":
        for i in (0, 1):
            if raw.removesuffix("\n") == task.payload(i):
                raw = canonical([task.case.refs[i]])
                break
        else:
            return None
    try:
        return resolve_review_refs(raw, selected, **host)
    except WireError:
        return None


def _read(archive, records):
    if type(archive) is not dict or archive.keys() != {"study", "model", "packages", "predictions"}:
        raise ValueError("unexpected archive fields")
    if (
        archive["study"] != fingerprint(records)
        or archive["model"] not in MODELS.values()
        or archive["packages"] != PACKAGES
    ):
        raise ValueError("wrong design, checkpoint or packages")
    tasks = schedule(records)
    predictions = archive["predictions"]
    if type(predictions) is not list or len(predictions) != len(tasks):
        raise ValueError("expected every response")
    by_block = defaultdict(list)
    for task, row in zip(tasks, predictions, strict=True):
        if type(row) is not list or len(row) != 5 or row[0] != task.key:
            raise ValueError("wrong menu or generation order")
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
            raise ValueError("invalid generation metadata")
        by_block[task.case.block].append((task, row))
    for block, group in sorted(by_block.items()):
        with desk(block) as (case, host):
            for task, (_, raw, inputs, generated, finish) in group:
                if case != task.case:
                    raise ValueError("desk changed during replay")
                choice = raw.removesuffix("\n")
                if choice == task.payload(task.target):
                    outcome = "correct"
                elif choice == task.payload(1 - task.target):
                    outcome = "other"
                else:
                    outcome = "invalid"
                delivered = receive(task, raw, host)
                expected = [case.values[task.target]] if outcome == "correct" else None
                if canonical(delivered) != canonical(expected):
                    raise ValueError("receiver disagrees with reference delivery")
                yield dict(
                    block=block,
                    split=case.split,
                    arm=task.arm,
                    target=FIELDS[task.target],
                    reverse=task.reverse,
                    key=task.key,
                    expected=task.payload(task.target),
                    raw=raw,
                    outcome=outcome,
                    inputs=inputs,
                    generated=generated,
                    finish=finish,
                )


def _summary(rows):
    methods = {}
    pairs = {}
    for arm in ARMS:
        replies = [r for r in rows if r["arm"] == arm]
        counts = Counter(r["outcome"] for r in replies)
        wins = Counter((r["block"], r["target"]) for r in replies if r["outcome"] == "correct")
        pairs[arm] = {key for key, count in wins.items() if count == 2}
        methods[arm] = dict(
            **{key: counts[key] for key in ("correct", "other", "invalid")},
            both=len(pairs[arm]),
            status=sum(r["target"] == "status" and r["outcome"] == "correct" for r in replies),
            inputs=sum(r["inputs"] for r in replies),
            generated=sum(r["generated"] for r in replies),
            truncated=sum(r["finish"] == "length" for r in replies),
        )
    ref, alias = pairs["ref"], pairs["alias"]
    return dict(
        methods=methods,
        matched=dict(
            both=len(ref & alias),
            ref_only=len(ref - alias),
            alias_only=len(alias - ref),
            neither=len(rows) // 6 - len(ref | alias),
        ),
    )


def score(archive, *, details=False):
    rows = list(_read(archive, cases()))
    report = dict(
        model=next(k for k, v in MODELS.items() if v == archive["model"]), study=archive["study"]
    )
    for split in ("development", "heldout"):
        report[split] = _summary([r for r in rows if r["split"] == split])
    if details:
        report["details"] = rows
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    print(canonical(score(load(args.path), details=args.details)))
