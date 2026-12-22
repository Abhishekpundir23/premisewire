"""Reproduce the paired build study from saved synthetic captures."""

import json
import sys
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

from premisewire import canonical, pin_build, review_build, verify_build_review

from ..journal.schedules import reject, require
from .cases import invalid, pairs, stamp
from .direct import compare, history, verdict

STAMP = "6def3a1df3c4a351c78df387e4ce263469369f86d758b0f9e89ae15f5d405c16"


def _score(row, totals, prior):
    left, right = row["left"], row["right"]
    reference = compare(
        left,
        right,
        left_commits=row["modes"]["left_mode"] == "commits",
        right_commits=row["modes"]["right_mode"] == "commits",
    )
    report = json.loads(row["packet"])
    trial = report["analysis"]
    name = row["name"]
    # This check was added after the planned run exposed three missed resolutions.
    require(canonical(report.pop("exact")) == canonical(reference), name)
    prior.update(canonical(report).encode() + b"\n")
    expected = {key: reference[key] if reference[key] <= 256 else None for key in ("left", "right")}
    require(trial["schedules"] == expected, name)
    capped = None in expected.values()
    for key, records in (("left", left), ("right", right)):
        require(trial["observed"][key]["after"] == verdict(records), name)
        require(report[key]["samples"] == len(records), name)
        require(len(report[key]["publications"]) == len(history(records)) - 1, name)
        require(row["context"][key]["fingerprints"] == [c["fingerprint"] for c in records], name)

    for axis in ("verdict", "evidence"):
        answer = trial[axis]
        gold = reference[axis]
        require(answer["result"] in ("uncertain", gold), name)
        if capped:
            require(answer["result"] == trial["observed"][axis]["result"], name)
            require(all(answer[k] is None for k in ("left", "right", "shared")), name)
        else:
            require(answer["result"] == gold, name)
            counts = (
                (reference["left"], reference["right"], reference["shared"])
                if axis == "evidence"
                else (1, 1, int(gold == "same"))
            )
            require(tuple(answer[k] for k in ("left", "right", "shared")) == counts, name)
        totals[f"{axis}_{answer['result']}"] += 1
        totals[f"{axis}_withheld"] += answer["result"] != gold
    if max(history(left), key=len) == max(history(right), key=len):
        totals["closing_match_but_" + reference["evidence"]] += 1
    totals.update(
        pairs=1,
        capped=capped,
        packet_bytes=len(row["packet"].encode()),
        context_bytes=len(canonical(row["context"]).encode()),
    )


def _trial(name, a, b):
    left, right = a["captures"], b["captures"]
    modes = dict(left_mode=a["mode"], right_mode=b["mode"])
    host = pin_build(left, right, **modes)
    report = review_build(left, right, expected=host)
    data = canonical(report).encode()
    checked = verify_build_review(data, left, right, expected=host)
    require(canonical(checked).encode() == data, name)
    wrong = deepcopy(report)
    result = wrong["analysis"]["verdict"]
    result["result"] = "different" if result["result"] == "same" else "same"
    altered = deepcopy(report)
    altered["exact"]["shared"] += 1
    reject(verify_build_review, canonical(altered).encode(), left, right, expected=host)
    changed = deepcopy(host)
    changed["left"]["mode"] = "snapshots" if a["mode"] == "commits" else "commits"
    failures = [
        (canonical(wrong).encode(), left, host),
        (data + b"\n", left, host),
        (data, left, changed),
        (data, left[::-1], host),
    ]
    if name == "replays":
        failures.append((data, left[1:], host))
    for packet, history_a, expected in failures:
        reject(verify_build_review, packet, history_a, right, expected=expected)
    return dict(
        name=name, left=left, right=right, modes=modes, context=host, packet=data.decode()
    ), len(failures)


def _cli(sample):
    """Use actual files for both tools. Simulate the independently trusted collector."""

    def invoke(*args, status=0):
        proc = run([sys.executable, *args], capture_output=True, timeout=30)
        require(proc.returncode == status, proc.stderr[:500].decode(errors="replace"))
        require(not (proc.stdout if status else proc.stderr), "unexpected CLI output")
        return proc.stdout

    with TemporaryDirectory() as folder:
        flags, modes = [], []
        for side in ("left", "right"):
            flags.append("--" + side)
            if sample["modes"][side + "_mode"] == "commits":
                modes.append("--" + side + "-commits")
            for i, capture in enumerate(sample[side]):
                path = Path(folder) / f"{side}-{i}.json"
                path.write_bytes(canonical(capture).encode())
                flags.append(path)
        raw = invoke("-I", Path(__file__).with_name("direct.py"), *flags, *modes)
        require(json.loads(raw) == json.loads(sample["packet"])["exact"], "script result")
        exe = ["-m", "premisewire"]
        ctx = Path(folder) / "context.json"
        data = Path(folder) / "report.json"
        ctx.write_bytes(invoke(*exe, "pin-build", *flags, *modes))
        require(ctx.read_bytes() == canonical(sample["context"]).encode(), "collector")
        review = [*exe, "review-build", "--expect", ctx, *flags]
        packet = invoke(*review)
        require(packet == sample["packet"].encode(), "producer")
        data.write_bytes(packet)
        require(invoke(*review, "--verify", data) == packet, "receiver")
        data.write_bytes(packet + b"\n")
        invoke(*review, "--verify", data, status=2)
        first = flags[1]
        first.write_bytes(b"null")
        invoke(*review, status=2)


def study():
    samples, bad = list(pairs()), list(invalid())
    require(stamp(samples, bad) == STAMP, "input mismatch")
    digest, prior = sha256(), sha256()
    rows, scores = [], defaultdict(Counter)
    rejected = 0
    for group, name, a, b in samples:
        row, n = _trial(name, a, b)
        rejected += n
        _score(row, scores[group], prior)
        if name in ("replays", "late_failure"):
            _cli(row)
        rows.append(row)
        digest.update(row["packet"].encode() + b"\n")
    for _, left, right in bad:
        reject(pin_build, left, right)
        rejected += 1
    require(
        prior.hexdigest() == "24a51e7d183629ca16822791ba04e2d0f4cfbeaa606f2f582e1c033958e81241",
        "the original general comparison changed",
    )
    worker = Path(__file__).with_name("peer.mjs")
    request = canonical(dict(rows=rows, invalid=bad)).encode()
    peer = run(["node", worker], input=request, capture_output=True, timeout=120)
    require(peer.returncode == 0, peer.stderr[:1200].decode(errors="replace"))
    checks = dict(verified=len(rows), rejected=rejected, altered_exact=len(rows))
    require(json.loads(peer.stdout) == checks, "peer totals")
    return dict(
        inputs=STAMP,
        verified=len(rows),
        rejected=rejected,
        samples=scores,
        original_digest=prior.hexdigest(),
        exact_regression=dict(matches=len(rows), altered_refused=len(rows)),
        packet_digest=digest.hexdigest(),
    )


if __name__ == "__main__":
    print(canonical(study()))
