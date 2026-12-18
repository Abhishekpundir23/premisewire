"""Exploratory replay after scoring. Change JSON spacing rules only, never the model reply."""

import argparse
from collections import Counter
from itertools import groupby
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.protocol import decode
from premisewire.review_draft import resolve_model_refs

from .corpus import FIELDS, desk
from .score import load, receive, score
from .study import ARMS, Task


def _spaced(task, raw, host):
    if task.arm == "ref":
        try:
            return resolve_model_refs(raw, [task.case.slot(task.target)], **host)
        except WireError:
            return None
    # Give the two control arms exactly the same whitespace allowance.
    try:
        value = decode(raw)
    except WireError:
        return None
    compact = canonical(value)
    if compact not in (task.payload(0), task.payload(1)):
        return None
    if compact != raw.translate(str.maketrans("", "", " \r\n\t")):
        return None
    return receive(task, compact, host)


def replay(archive):
    report = score(archive, details=True)
    output = dict(model=report["model"], study=report["study"])
    added = []
    for block, entries in groupby(report["details"], key=lambda row: row["block"]):
        with desk(block) as (record, host):
            for row in entries:
                task = Task(record, FIELDS.index(row["target"]), row["reverse"], row["arm"])
                if task.key != row["key"]:
                    raise ValueError("mismatched prompt")
                delivered = _spaced(task, row["raw"], host)
                row["accepted"] = delivered is not None
                if delivered is not None:
                    if canonical(delivered) != canonical([record.values[task.target]]):
                        raise ValueError("wrong cell released")
                    if row["outcome"] != "correct":
                        added.append(task.key)
                elif row["outcome"] == "correct":
                    raise ValueError("previously valid response rejected")

    for split in ("development", "heldout"):
        output[split] = {}
        for arm in ARMS:
            rows = [r for r in report["details"] if r["split"] == split and r["arm"] == arm]
            wins = Counter((r["block"], r["target"]) for r in rows if r["accepted"])
            output[split][arm] = dict(
                trials=len(rows),
                strict=report[split]["methods"][arm]["correct"],
                delivered=sum(wins.values()),
                both=sum(v == 2 for v in wins.values()),
            )
    output["added"] = sorted(added)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    print(canonical(replay(load(parser.parse_args().path))))
