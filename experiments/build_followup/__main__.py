"""Exercise Python and Node.js against the same independent fixtures."""

import json
from hashlib import sha256
from pathlib import Path
from subprocess import run

import premisewire as pw

from ..journal.schedules import reject, require
from .study import measure


def exercise(t, explanation, series, host):
    reads, replace = "", None

    def reader(label, row):
        def lookup():
            nonlocal reads
            reads += label
            return dict(row, revision=row["revision"] + 1) if reads == replace else row

        return lookup

    def check_reads(expected):
        nonlocal reads
        require(reads == expected, "unexpected archive read order")
        reads = ""

    args = (t["first"].encode(), explanation, *series)
    kwargs = dict(expected=host, grant=t["grant"], lookup=reader("1", t["row"]))
    plan = t["plan"].encode()
    issued = pw.plan_build_followup(*args, **kwargs)
    require(pw.canonical(issued) == t["plan"], "issued plan")
    check_reads("1")
    checked = pw.verify_build_followup(plan, *args, **kwargs)
    require(pw.canonical(checked) == t["plan"], "verified plan")
    check_reads("1")

    kwargs.update(next_grant=t["next_grant"], next_lookup=reader("2", t["next_row"]))
    issued = pw.answer_build_followup(plan, *args, **kwargs)
    require(pw.canonical(issued) == t["result"], "issued second answer")
    check_reads("121")
    data = t["result"].encode()
    checked = pw.verify_build_followup_answer(data, plan, *args, **kwargs)
    require(pw.canonical(checked) == t["result"], "verified second answer")
    check_reads("121")
    for replace in ("1", "12", "121"):
        reject(pw.verify_build_followup_answer, data, plan, *args, **kwargs)
        check_reads(replace)


def peer(rows):
    other = run(
        ["node", Path(__file__).with_name("peer.mjs")],
        input=pw.canonical(rows).encode(),
        capture_output=True,
        timeout=300,
    )
    require(other.returncode == 0, other.stderr[:1200].decode(errors="replace"))
    return json.loads(other.stdout)


def stream(rows, field):
    digest, size = sha256(), 0
    for row in rows:
        for trial in row["trials"]:
            packet = trial[field].encode()
            digest.update(packet + b"\n")
            size += len(packet)
    return dict(sha256=digest.hexdigest(), bytes=size)


def study():
    stats, rows = measure()
    verified = 0
    for row in rows:
        series = row["series"]
        host = pw.pin_build(*series, **row["modes"])
        explanation = pw.canonical(pw.explain_build(*series, expected=host)).encode()
        for trial in row["trials"]:
            exercise(trial, explanation, series, host)
            verified += 1
    checks = dict(verified=verified, rejected=3 * verified)
    require(peer(rows) == checks, "peer totals")
    return dict(**stats, **checks, plans=stream(rows, "plan"), answers=stream(rows, "result"))


if __name__ == "__main__":
    print(pw.canonical(study()))
