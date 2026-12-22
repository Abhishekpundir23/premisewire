"""Exercise the two explanation readers and compare one-step archive questions."""

import json
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from subprocess import run

from premisewire import canonical, explain_build, pin_build, verify_build_explanation

from ..journal.schedules import reject, require
from .cases import STAMP, pairs, stamp
from .reference import check, settled


def _trial(name, a, b):
    left, right = a["captures"], b["captures"]
    modes = dict(left_mode=a["mode"], right_mode=b["mode"])
    context = pin_build(left, right, **modes)
    report = explain_build(left, right, expected=context)
    packet = canonical(report)
    wire = packet.encode()
    checked = verify_build_explanation(wire, left, right, expected=context)
    require(canonical(checked) == packet, name)
    require(checked["context"] == sha256(canonical(context).encode()).hexdigest(), name)
    require(checked["format"] == "premisewire/build-explanation/1", name)

    wrong = deepcopy(report)
    wrong["exact"]["shared"] += 1
    changed = deepcopy(report)
    if changed["question"]:
        changed["question"]["jobs"].reverse()
    else:
        changed["reason"] = None if changed["reason"] else dict(kind="missing")
    other = deepcopy(context)
    other["left"]["mode"] = "snapshots" if a["mode"] == "commits" else "commits"
    for data, expected in (
        (canonical(wrong).encode(), context),
        (canonical(changed).encode(), context),
        (wire + b"\n", context),
        (wire, other),
    ):
        reject(verify_build_explanation, data, left, right, expected=expected)
    row = dict(name=name, left=left, right=right, modes=modes, context=context, packet=packet)
    return row, checked


def _score(count, report, a, b, unique, seen):
    count["pairs"] += 1
    count[report["exact"]["evidence"]] += 1
    if report["reason"]:
        count[report["reason"]["kind"]] += 1
    questions = check(report, a, b)
    fresh = report["context"] not in seen
    seen.add(report["context"])
    if questions is None:
        return
    actual, baseline, stronger, best = questions
    chosen, first = settled(actual), settled(baseline)
    for method, n in (("chosen", chosen), ("first", first)):
        count[method + "_settled"] += n
        count[method + "_open"] += 3 - n
        count[method + "_always"] += n == 3
    count["chosen_more"] += chosen > first
    count["first_more"] += first > chosen
    count["equal"] += first == chosen
    if fresh:
        known = settled(stronger)
        unique.update(
            uncertain=1,
            chosen_settled=chosen,
            first_settled=first,
            known_settled=known,
            chosen_always=chosen == 3,
            first_always=first == 3,
            known_always=known == 3,
            best_settled=best,
            chosen_more=chosen > first,
            first_more=first > chosen,
            chosen_beats_known=chosen > known,
            known_beats_chosen=known > chosen,
            chosen_below_best=chosen < best,
            known_below_best=known < best,
        )


def study():
    samples = list(pairs())
    require(stamp(samples) == STAMP, "sample digest")
    rows, totals = [], defaultdict(Counter)
    unique, seen = Counter(), set()
    digest, size = sha256(), 0
    for group, name, a, b in samples:
        row, report = _trial(name, a, b)
        _score(totals[group], report, a, b, unique, seen)
        rows.append(row)
        wire = row["packet"].encode()
        size += len(wire)
        digest.update(wire + b"\n")

    worker = Path(__file__).with_name("peer.mjs")
    peer = run(
        ["node", worker],
        input=canonical(dict(rows=rows)).encode(),
        capture_output=True,
        timeout=120,
    )
    require(peer.returncode == 0, peer.stderr[:1200].decode(errors="replace"))
    checks = dict(verified=len(rows), rejected=4 * len(rows))
    require(json.loads(peer.stdout) == checks, "peer totals")
    return dict(
        **checks,
        inputs=STAMP,
        packet_digest=digest.hexdigest(),
        packet_bytes=size,
        samples=totals,
        exploratory=dict(contexts=len(seen), **unique),
    )


if __name__ == "__main__":
    print(canonical(study()))
