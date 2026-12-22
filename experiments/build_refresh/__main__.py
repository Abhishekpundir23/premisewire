"""Compare display policies and check complete handoffs in both runtimes."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from subprocess import run

from premisewire import (
    bookmark_build_answer,
    canonical,
    refresh_build_answer,
    verify_build_refresh,
)

from ..build_explanation.cases import stamp
from ..journal.schedules import reject, require
from .cases import STAMP, opening, pairs
from .policies import Host, local, score


def raw(obj):
    return canonical(obj).encode()


def _record(options, trial):
    return dict(
        format="premisewire/build-refresh/1",
        bookmark=stamp(options["bookmark"]),
        opening=stamp(trial["opening"]),
        closing=stamp(trial["closing"]),
        status=trial["status"],
        current=trial["current"],
    )


def _issue(args, options, trial):
    host = Host(trial)
    result = refresh_build_answer(*args, **options, authority=host.authority, lookup=host.lookup)
    packet = raw(result)
    require(packet == raw(_record(options, trial)), trial["name"])
    reads = int(trial["status"] not in ("withdrawn", "recaptured"))
    require(host.counts == dict(authority_reads=2, archive_reads=reads), "refresh costs")
    check = Host(trial)
    reply = verify_build_refresh(
        packet, *args, **options, authority=check.authority, lookup=check.lookup
    )
    require(raw(reply) == packet and check.counts == host.counts, "verification costs")
    wrong = "withdrawn" if result["status"] == "current" else "current"
    forged = raw(dict(result, status=wrong))
    check = Host(trial)
    reject(
        verify_build_refresh,
        forged,
        *args,
        **options,
        authority=check.authority,
        lookup=check.lookup,
    )
    return packet, score(trial, result["current"], host)


def _exercise(case, item, totals, statuses, digest, checks):
    old, bookmark = item["old"], item["bookmark"]
    previous = raw(old["answer"])
    args = previous, raw(case["report"]), *case["series"]
    expected = case["host"]
    saved = bookmark_build_answer(
        *args, expected=expected, grant=old["authority"]["grant"], lookup=lambda: old["row"]
    )
    require(raw(saved) == raw(bookmark), "incorrect bookmark")
    options = dict(expected=expected, bookmark=bookmark)
    samples = {}
    for trial in item["trials"]:
        for policy in ("cache", "checked_cache", "one_check", "two_checks"):
            host = Host(trial)
            current = local(policy, case["report"], old, host)
            if policy == "two_checks":
                require(current == trial["current"], "direct script")
            totals[policy].update(score(trial, current, host))
        packet, costs = _issue(args, options, trial)
        totals["refresh"].update(costs)
        statuses[trial["status"]] += 1
        digest.update(packet + b"\n")
        checks.update(verified=1, rejected=1, packet_bytes=len(packet))
        samples[trial["name"]] = (packet, trial)

    before = samples["same"][0]
    host = Host(samples["withdrawn"][1])
    reject(
        verify_build_refresh, before, *args, **options, authority=host.authority, lookup=host.lookup
    )
    require(host.counts == dict(authority_reads=2, archive_reads=0), "retired access")
    invalid = Host(samples["same"][1])
    reject(
        refresh_build_answer,
        previous + b"\n",
        *args[1:],
        **options,
        authority=invalid.authority,
        lookup=invalid.lookup,
    )
    require(not sum(invalid.counts.values()), "access before validating original")
    checks.update(rejected=2, openings=1)


def study():
    histories = list(pairs())
    require(stamp(histories) == STAMP, "input digest")
    cases = [opening(*pair) for pair in histories]
    original = raw(cases)
    totals = {
        policy: Counter()
        for policy in ("cache", "checked_cache", "one_check", "two_checks", "refresh")
    }
    statuses, checks = Counter(), Counter()
    digest = sha256()
    for case in cases:
        for item in case["openings"]:
            _exercise(case, item, totals, statuses, digest, checks)
    require(raw(cases) == original, "changed fixture")
    peer = run(
        ["node", Path(__file__).with_name("peer.mjs")],
        input=original,
        capture_output=True,
        timeout=180,
    )
    require(peer.returncode == 0, peer.stderr[:1200].decode(errors="replace"))
    summary = dict(checks, packet_digest=digest.hexdigest())
    require(json.loads(peer.stdout) == summary, "peer counts or canonical packets")
    return dict(inputs=STAMP, schedules=stamp(cases), **summary, statuses=statuses, policies=totals)


if __name__ == "__main__":
    print(canonical(study()))
