"""Compare a fresh poll, local answer and independently checked answer in two runtimes."""

import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from subprocess import run

from premisewire import answer_build, canonical, explain_build, pin_build, verify_build_answer

from ..build_explanation.cases import STAMP, pairs, stamp
from ..build_explanation.reference import first_seen
from ..journal.schedules import reject, require
from .records import archive_rows


def _exercise(trial, explanation, series, context):
    reads = 0

    def lookup():
        nonlocal reads
        reads += 1
        return row

    row, grant, packet = trial["row"], trial["grant"], trial["packet"]
    args = dict(expected=context, grant=grant, lookup=lookup)
    issued = answer_build(explanation, *series, **args)
    require(reads == 1 and canonical(issued) == packet, "issued answer")
    data = packet.encode()
    checked = verify_build_answer(data, explanation, *series, **args)
    require(reads == 2 and canonical(checked) == packet, "verified answer")

    # A plausible alternative decision with its own consistent counts.
    alternate = "after" if checked["answer"] == "before" else "before"
    branch = json.loads(explanation)["outcomes"][alternate]
    wrong = dict(
        checked, answer=alternate, updated=dict(branch, verdict=checked["original"]["verdict"])
    )
    reject(verify_build_answer, canonical(wrong).encode(), explanation, *series, **args)
    row = dict(row, revision=row["revision"] + 1)
    reject(verify_build_answer, data, explanation, *series, **args)


def _poll(series, modes, report, trial, explanation):
    # An additional copy of the last snapshot adds no new cuts in the order.
    index = ("left", "right").index(report["question"]["side"])
    fresh = list(series)
    fresh[index] = [*series[index], series[index][-1]]
    host = pin_build(*fresh, **modes)
    new = explain_build(*fresh, expected=host)
    require(new["exact"] == report["exact"], "poll changed the order counts")
    require(new["context"] != report["context"], "poll omitted from the context")
    reads = []

    def lookup():
        reads.append(1)
        return trial["row"]

    reject(
        verify_build_answer,
        trial["packet"].encode(),
        explanation,
        *fresh,
        expected=host,
        grant=trial["grant"],
        lookup=lookup,
    )
    require(not reads, "stale explanation opened the archive")


def score(report, trials, *, enumerate_pairs):
    """Weight each relation once and separately count compatible pairs of full histories."""
    stats = Counter(questions=1)
    for trial in trials:
        answer = json.loads(trial["packet"])
        result = answer["updated"]
        if answer["answer"] is None:
            require(result == report["exact"], "incomplete record changed the outcome")
            stats["missing"] += 1
            continue
        stats[result["evidence"]] += 1
        if enumerate_pairs:
            common = result["shared"]
            different = result["left"] * result["right"] - common
            label = result["evidence"]
            require(label != "same" or different == 0, "false match")
            require(label != "different" or common == 0, "false difference")
            prefix = "open_" if label == "uncertain" else "resolved_"
            stats[prefix + "equal"] += common
            stats[prefix + "unequal"] += different
    if enumerate_pairs:
        original = report["exact"]
        equal = stats["open_equal"] + stats["resolved_equal"]
        unequal = stats["open_unequal"] + stats["resolved_unequal"]
        require(equal == original["shared"], "inconsistent shared orders")
        require(equal + unequal == original["left"] * original["right"], "lost orders")
    return stats


def study():
    samples = list(pairs())
    require(stamp(samples) == STAMP, "frozen sample digest")
    rows = []
    digest, size = sha256(), 0
    groups = defaultdict(Counter)
    totals, unique, seen = Counter(), Counter(), set()
    for group, name, a, b in samples:
        series = a["captures"], b["captures"]
        modes = dict(left_mode=a["mode"], right_mode=b["mode"])
        host = pin_build(*series, **modes)
        report = explain_build(*series, expected=host)
        trials = archive_rows(report, a, b)
        if not trials:
            continue
        require(len(trials) == 6, name)
        explanation = canonical(report).encode()
        _poll(series, modes, report, trials[0], explanation)
        for trial in trials:
            _exercise(trial, explanation, series, host)
            packet = trial["packet"].encode()
            digest.update(packet + b"\n")
            size += len(packet)

        stats = score(report, trials, enumerate_pairs=len(first_seen(series[0])) <= 6)
        totals.update(stats)
        groups[group].update(stats)
        if report["context"] not in seen:
            unique.update(stats)
            seen.add(report["context"])
        rows.append(dict(name=name, series=series, modes=modes, trials=trials))

    peer = run(
        ["node", Path(__file__).with_name("peer.mjs")],
        input=canonical(rows).encode(),
        capture_output=True,
        timeout=180,
    )
    require(peer.returncode == 0, peer.stderr[:1200].decode(errors="replace"))
    checks = dict(verified=6 * len(rows), rejected=13 * len(rows))
    require(json.loads(peer.stdout) == checks, "peer totals")
    return dict(
        inputs=STAMP,
        samples=len(samples),
        **checks,
        packet_digest=digest.hexdigest(),
        packet_bytes=size,
        totals=totals,
        groups=groups,
        distinct=unique,
    )


if __name__ == "__main__":
    print(canonical(study()))
