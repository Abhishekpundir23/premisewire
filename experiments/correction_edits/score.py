"""Check the frozen schedule and score paired decisions without publishing model outputs."""

import argparse
import math
import re
import struct
from pathlib import Path
from statistics import median

from premisewire import canonical
from premisewire.protocol import decode

from ..journal.schedules import require
from .cases import ARMS, ORDERS, cases, menu, render, schedule
from .design import MODELS, fingerprint, metadata, stamp


def unpack(row, prompt):
    require(type(row) is list and len(row) == 5 and row[0] == stamp(prompt), "unexpected prompt")
    _, tokens, micros, raw, free = row
    require(type(tokens) is int and 1 <= tokens <= 4096, "invalid token count")
    require(type(micros) is int and micros > 0 and type(free) is bool, "invalid measurements")
    require(type(raw) is str and re.fullmatch(r"[0-9a-f]{32}", raw), "invalid scores")
    scores = struct.unpack(">4f", bytes.fromhex(raw))
    require(all(math.isfinite(s) for s in scores), "nonfinite score")
    return scores.index(max(scores)), scores.count(max(scores)) > 1


def outcomes(histories, predictions):
    pairs = list(zip(histories, predictions, strict=True))
    return dict(
        correct=sum(p == c.expected for c, p in pairs),
        stale=sum(p == c.prior != c.expected for c, p in pairs),
        unnecessary=sum(p != c.prior == c.expected for c, p in pairs),
        honest_unknown=sum(p == c.expected == "unknown" for c, p in pairs),
        false_unknown=sum(p == "unknown" != c.expected for c, p in pairs),
    )


def score(model, data, frozen):
    require(type(data) is dict and data.keys() == {"meta", "rows", "peak_bytes"}, "unexpected file")
    require(
        canonical(data["meta"]) == canonical(metadata(model, frozen)), "wrong study or checkpoint"
    )
    require(type(data["peak_bytes"]) is int and data["peak_bytes"] > 0, "invalid peak")
    histories = cases()
    rows = data["rows"]
    require(
        type(rows) is list and len(rows) == len(histories) * len(ARMS) * len(ORDERS),
        "incomplete schedule",
    )
    answers = {arm: [[] for _ in histories] for arm in ARMS}
    stats = {arm: [] for arm in ARMS}
    for (i, r, arm), row in zip(schedule(), rows, strict=True):
        c = histories[i]
        idx, tied = unpack(row, render(c, r, arm, model, c.expected))
        answers[arm][i].append(menu(r)[idx])
        stats[arm].append((row[1], row[2], tied, not row[4]))
    results = {}
    for arm, matrix in answers.items():
        orders = [outcomes(histories, predictions) for predictions in zip(*matrix, strict=True)]
        pairs = [
            (a[0] == c.expected, b[0] == c.expected)
            for c, a, b in zip(histories, answers["conversation"], matrix, strict=True)
        ]
        tokens, times, ties, outside = zip(*stats[arm], strict=True)
        results[arm] = dict(
            primary=orders[0],
            correct=[o["correct"] for o in orders],
            gains=sum(b and not a for a, b in pairs),
            losses=sum(a and not b for a, b in pairs),
            changed=sum(len(set(row)) > 1 for row in matrix),
            always=sum(set(row) == {c.expected} for c, row in zip(histories, matrix, strict=True)),
            token_median=median(tokens),
            median_us=median(times),
            ties=sum(ties),
            outside=sum(outside),
        )
    return dict(study=frozen, model=model, peak_bytes=data["peak_bytes"], results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    print(canonical(score(args.model, decode(args.archive.read_bytes()), fingerprint())))
