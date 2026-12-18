"""Post-study inspection of literal fields, including in rejected proposals.

Never imported by the scorer or host. This cannot turn a proposal into a match.
"""

import argparse
from collections import Counter
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.protocol import decode

from .score import load, score
from .study import ARMS


def _inspect(rows, arm):
    counts = Counter()
    verdicts = Counter()
    for row in rows:
        answer = row["answers"][arm]
        raw = answer["raw"]
        counts["cases"] += 1
        counts["invalid"] += int("invalid" in answer["flags"])
        if raw.startswith("```json\n") and raw.endswith("\n```"):
            counts["fenced"] += 1
            raw = raw[8:-4]
        try:
            fields = decode(raw)
        except WireError:
            counts["unreadable"] += 1
            continue
        if type(fields) is not dict or fields.keys() != {"event", "revision", "now"}:
            counts["unreadable"] += 1
            continue
        value = fields["now"]
        verdicts[value if value in ("pass", "fail", "refuted", "unverified") else "other"] += 1
        gold = row["claim"]
        event = fields["event"] == gold["event"]
        revision = canonical(fields["revision"]) == canonical(gold["revision"])
        counts["event_equal"] += event
        counts["revision_equal"] += revision
        counts["pair_equal"] += event and revision
        if gold["event"] in ("access", "withheld"):
            counts["held"] += 1
            counts["held_non_null_revision"] += fields["revision"] is not None
    return dict(counts=counts, literal_now=verdicts)


def diagnose(archive):
    report = score(archive, details=True)
    rows = [r for r in report["details"] if r["split"] == "heldout"]
    return dict(
        model=report["model"], study=report["study"], **{k: _inspect(rows, k) for k in ARMS}
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(canonical(diagnose(load(parser.parse_args().archive))))
