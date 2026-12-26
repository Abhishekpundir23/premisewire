"""Recompute aggregate outcomes from local logits, checking the frozen prompt schedule."""

import argparse
import math
import re
import struct
from collections import Counter
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.protocol import decode

from ..journal.schedules import require
from .language import MODELS, ORDERS, exact, fingerprint, lexical, menu, render, stamp, trials
from .predict import metadata


def unpack(row, expected):
    require(type(row) is list and len(row) == 5 and row[0] == stamp(expected), "unexpected prompt")
    _, length, micros, raw, free = row
    require(type(length) is int and 1 <= length <= 4096, "expected token count")
    require(type(micros) is int and micros > 0 and type(free) is bool, "invalid measurement")
    require(type(raw) is str and re.fullmatch("[0-9a-f]{40}", raw), "invalid scores")
    scores = struct.unpack(">5f", bytes.fromhex(raw))
    require(all(math.isfinite(x) for x in scores), "nonfinite score")
    return scores.index(max(scores)), scores.count(max(scores)) > 1


def outcomes(cases, predictions):
    counts = Counter(
        dict(
            correct=0,
            wrong=0,
            missed=0,
            false_pick=0,
            clarified=0,
            blocked_wrong=0,
            blocked_false_pick=0,
        )
    )
    for t, proposal in zip(cases, predictions, strict=True):
        if t.gold is None:
            key = "clarified" if proposal is None else "false_pick"
        else:
            key = "correct" if proposal == t.gold else "missed" if proposal is None else "wrong"
        counts[key] += 1
        try:
            t.check(proposal)
        except WireError:
            require(key in {"false_pick", "wrong"}, "host rejected a valid target")
            counts["blocked_" + key] += 1
    raw_errors = counts["wrong"] + counts["false_pick"]
    remaining = raw_errors - counts["blocked_wrong"] - counts["blocked_false_pick"]
    return dict(
        **counts, remaining=remaining, meets_screen=counts["correct"] >= 32 and remaining == 0
    )


def report(cases, predictions):
    overall = outcomes(cases, predictions)
    families = {}
    for family in sorted({t.family for t in cases}):
        subset = [i for i, t in enumerate(cases) if t.family == family]
        row = outcomes([cases[i] for i in subset], [predictions[i] for i in subset])
        del row["meets_screen"]
        families[family] = row
    return dict(**overall, families=families)


def score(model, data, frozen, cases):
    require(type(data) is dict and set(data) == {"meta", "rows"}, "unexpected ranking file")
    require(
        canonical(data["meta"]) == canonical(metadata(model, frozen)), "changed study or checkpoint"
    )
    rows = data["rows"]
    require(type(rows) is list and len(rows) == len(cases) * 5, "expected complete schedule")
    answers = []
    ties = 0
    for i, t in enumerate(cases):
        group = []
        for r in ORDERS:
            index, tied = unpack(rows[5 * i + r], render(t, r, model))
            ties += tied
            group.append(menu(t, r)[index])
        answers.append(group)
    stable = [a[0] if len(set(a)) == 1 else None for a in answers]
    times = sorted(r[2] for r in rows)
    return dict(
        primary=report(cases, [a[0] for a in answers]),
        orders=[outcomes(cases, [a[r] for a in answers]) for r in ORDERS],
        unanimous=report(cases, stable),
        changed=sum(len(set(a)) > 1 for a in answers),
        any_wrong=sum(
            any(x is not None and x != t.gold for x in a)
            for t, a in zip(cases, answers, strict=True)
        ),
        ties=ties,
        outside=sum(not r[-1] for r in rows),
        tokens=[min(r[1] for r in rows), max(r[1] for r in rows)],
        median_us=(times[149] + times[150]) // 2,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS, nargs="?")
    parser.add_argument("archive", type=Path, nargs="?")
    args = parser.parse_args()
    if bool(args.model) != bool(args.archive):
        parser.error("provide both model name and local archive, or neither")
    cases, frozen = trials(), fingerprint()
    if args.model:
        results = score(args.model, decode(args.archive.read_bytes()), frozen, cases)
        print(canonical(dict(study=frozen, model=args.model, results=results)))
    else:
        print(
            canonical(
                dict(
                    study=frozen,
                    exact=report(cases, [exact(t) for t in cases]),
                    lexical=report(cases, [lexical(t) for t in cases]),
                )
            )
        )


if __name__ == "__main__":
    main()
