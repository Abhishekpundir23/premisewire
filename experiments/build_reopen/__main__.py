"""Replay the same approval changes, archive faults and saved bytes in two runtimes."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from subprocess import run

import premisewire as pw

from ..build_explanation.cases import stamp
from ..journal.schedules import reject, require
from .cases import cases
from .policies import Host, local, score

FROZEN = "2b14261d11aafacbe8d69b68e76d1542d3d6b514192d22bc9bd55f0aec908db5"


def raw(value):
    return pw.canonical(value).encode()


def inputs(case):
    return (
        *(raw(case["old"][k]) for k in ("answer", "plan", "first")),
        raw(case["report"]),
        *case["series"],
    )


def expected(saved, trial):
    samples = [stamp(trial["opening"])] * trial["reads"].count("A")
    samples[-1] = stamp(trial["closing"])
    return dict(
        format="premisewire/build-followup-refresh/1",
        bookmark=stamp(saved),
        samples=samples,
        status=trial["status"],
        first=trial["first"],
        current=trial["current"],
    )


def check(args, options, trial):
    host = Host(trial)
    issued = pw.refresh_build_followup(*args, **options, **host.callbacks())
    packet = raw(issued)
    require(packet == raw(expected(options["bookmark"], trial)), trial["name"])
    require(host.reads == trial["reads"], "wrong archive or permission read order")
    reader = Host(trial)
    verified = pw.verify_build_followup_refresh(packet, *args, **options, **reader.callbacks())
    require(raw(verified) == packet and reader.reads == trial["reads"], "wrong verification")
    status = "withdrawn" if issued["status"] == "current" else "current"
    reject(
        pw.verify_build_followup_refresh,
        raw(dict(issued, status=status)),
        *args,
        **options,
        **Host(trial).callbacks(),
    )
    return packet, score(trial, issued["current"], host)


def exercise(case, totals, checks, statuses, digest):
    args = inputs(case)
    opening = case["trials"][0]
    host = Host(opening)
    saved = pw.bookmark_build_followup(*args, expected=case["host"], **host.callbacks())
    require(raw(saved) == raw(case["bookmark"]) and host.reads == "A1A2A1A", "unverified bookmark")
    options = dict(expected=case["host"], bookmark=saved)
    packets = {}
    for trial in case["trials"]:
        for policy in ("cache", "second", "guarded"):
            host = Host(trial)
            current = local(policy, case, host)
            totals[policy].update(score(trial, current, host))
        packet, counts = check(args, options, trial)
        packets[trial["name"]] = packet
        statuses[trial["status"]] += 1
        totals["paired"].update(counts)
        digest.update(packet + b"\n")
        checks.update(verified=1, rejected=1, packet_bytes=len(packet))
    retired = Host(next(t for t in case["trials"] if t["name"] == "withdraw-first"))
    reject(
        pw.verify_build_followup_refresh, packets["same"], *args, **options, **retired.callbacks()
    )
    require(retired.reads == "A", "replay read a withdrawn record")
    invalid = Host(opening)
    reject(pw.refresh_build_followup, args[0] + b"\n", *args[1:], **options, **invalid.callbacks())
    require(not invalid.reads, "consulted a source for a changed saved packet")
    checks.update(rejected=2, openings=1)


def study():
    fixtures = list(cases())
    original = raw(fixtures)
    require(sha256(original).hexdigest() == FROZEN, "unexpected inputs")
    checks, statuses, digest = Counter(), Counter(), sha256()
    totals = {k: Counter() for k in ("cache", "second", "guarded", "paired")}
    for case in fixtures:
        exercise(case, totals, checks, statuses, digest)
    require(raw(fixtures) == original, "changed fixture")
    summary = dict(checks, packet_digest=digest.hexdigest())
    peer = run(
        ["node", Path(__file__).with_name("peer.mjs")],
        input=original,
        capture_output=True,
        timeout=240,
    )
    require(peer.returncode == 0, peer.stderr[:1200].decode(errors="replace"))
    require(json.loads(peer.stdout) == summary, "peer counts or canonical packets")
    return dict(inputs=FROZEN, **summary, statuses=statuses, policies=totals)


if __name__ == "__main__":
    print(pw.canonical(study()))
