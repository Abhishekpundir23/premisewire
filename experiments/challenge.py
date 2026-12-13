"""Count bytes, requested observations and stale replies on synthetic captures.

Run PYTHONPATH=src python -m experiments.challenge [--details]. Each query
reuses the earlier verdict, assumes its citation is current or asserts both.
The three panels reuse the same pairs and are not independent samples.

Costs are canonical UTF-8 JSON bytes or binary challenge packets, without
transport framing, compression, trusted pins or the planner's source reads.
Full snapshots are two separate JSON documents. Both deltas are one-way JSON.
The all-changes comparison prices a hypothetical exchange of the same shape
with a fixed-length stand-in seal. The bare delta is just an array of
[attempt, mask, rows]. Its recipient already has the earlier capture and job
order and trusts the sender. It cannot authenticate the case or detect replay.
The pinned delta adds the workflow status and conclusion to reconstruct the
whole capture and compare its fingerprint to a trusted latest value. It
discloses every changed row and assumes the case and proposal are local.

When C arrives after planning A -> B, a changed B fingerprint invalidates the
proof even if the A -> C answer happens to match. Count both strict misses
and answer-level misses. A same-answer escalation is avoidable only in
hindsight if the application needs the answer alone. The status-only control
assumes access to both verdicts. The fingerprint control sees both capture pins.
"""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import combinations, product
from random import Random

from premisewire import WireError, canonical
from premisewire.challenge import answer_challenge, challenge_seal, plan_challenge, verify_challenge
from premisewire.challenge_binary import pack_challenge, unpack_challenge
from premisewire.github import capture_run
from premisewire.pilot import freeze_pilot
from premisewire.pilot_demo import demo_plan
from premisewire.protocol import decode

from .pilot import _proposals

_SEED = 18004
_SCOPES = {
    "status": ("status",),
    "receipt_current": ("receipt_current",),
    "both": ("status", "receipt_current"),
}


def _encode(value):
    return canonical(value).encode("utf-8")


def _packed(record):
    packet = pack_challenge(record)
    if _encode(unpack_challenge(packet)) != _encode(record):
        raise ValueError("binary round trip changed the JSON document")
    return len(packet)


def _budget(request, reply, all_request, all_reply):
    return dict(
        request=request,
        reply=reply,
        exchange=request + reply,
        all_request=all_request,
        all_reply=all_reply,
        all_changes=all_request + all_reply,
    )


def _capture(run, attempt, states):
    """Use stable job IDs within an attempt, including transitions out of the queue."""
    url = f"https://github.com/example/checks/actions/runs/{run}"
    sha = sha256(f"checks-{run}".encode()).hexdigest()[:40]
    required = [f"Tests {i:02}" for i in range(len(states))]
    jobs = []
    for i, state in enumerate(states):
        if state == "missing":
            continue
        pending = state in ("queued", "in_progress")
        jobs.append(
            dict(
                name=required[i],
                databaseId=run * 100 + attempt * 20 + i,
                status=state if pending else "completed",
                conclusion=None if pending else state,
            )
        )
    running = any(row["status"] != "completed" for row in jobs)
    failed = any(s in ("failure", "timed_out") for s in states)
    export = dict(
        url=f"{url}/attempts/{attempt}",
        workflowDatabaseId=84026,
        databaseId=run,
        headSha=sha,
        attempt=attempt,
        jobs=jobs,
        status="in_progress" if running else "completed",
        conclusion=None if running else "failure" if failed else "success",
    )
    return capture_run(export, sha, required)


def _generated():
    """Eight strata per width. The mixture is deliberate, not an incidence estimate."""
    rng = Random(_SEED)
    outcomes = ("success", "failure", "timed_out", "missing", "cancelled", "skipped")

    def replace(rows, state, i):
        return rows[:i] + [state] + rows[i + 1 :]

    for width in range(1, 17):
        first = rng.randrange(width)
        passed = ["success"] * width
        waiting = ["queued"] * width

        mixed = [rng.choice(outcomes) for _ in range(width)]
        resolved = ["queued" if s == "missing" else s for s in mixed]
        cases = (
            ("progress", waiting, replace(waiting, "in_progress", first)),
            ("sparse", replace(passed, "in_progress", first), passed),
            ("dense", waiting, passed),
            ("failed", waiting, replace(resolved, "failure", first)),
            ("repeated", passed, passed),
            ("partial", passed, replace(passed, "missing", first)),
            ("timeouts", passed, ["timed_out"] * width),
            ("mixed", mixed, [rng.choice(outcomes) for _ in range(width)]),
        )
        for i, (label, old, new) in enumerate(cases):
            run = 8_100_000 + 10 * width + i
            yield dict(
                id=f"{label}-{width:02}",
                before=_capture(run, 1, old),
                after=_capture(run, 1 if i < 4 else 2, new),
            )


def _rows(capture):
    return [
        [row["id"], row["status"], row["conclusion"]] for _, row in sorted(capture["jobs"].items())
    ]


def _state(row):
    return {"success": 1, "failure": -1, "timed_out": -1}.get(row[2], 0)


def _verdict(states):
    if -1 in states:
        return "refuted"
    return "supported" if all(states) else "unknown"


def _answer(attempt, rows, before):
    """Ordinary application control. Ignore all derived fields and workflow rollups."""

    def decisive(jobs):
        return {i: row for i, row in enumerate(jobs) if _state(row)}

    return dict(
        status=_verdict(list(map(_state, rows))),
        receipt_current=attempt == before["attempt"] and decisive(_rows(before)) == decisive(rows),
    )


def _pick(answer, fields):
    return {field: answer[field] for field in fields}


def _minimum(rows, changed, rerun):
    """Try every subset and all three states of every hidden changed job.

    The unchanged rows and the mask are public. At a same-attempt update no
    earlier completed job can change. A new decisive observation therefore
    expires the citation. No hints from hashes or the choice of subset count.
    """
    states = list(map(_state, rows))
    best = {name: [] for name in _SCOPES}
    subsets = worlds = 0
    for size in range(len(changed) + 1):
        for shown in combinations(changed, size):
            subsets += 1
            hidden = sorted(set(changed) - set(shown))
            answers = set()
            for rest in product((-1, 0, 1), repeat=len(hidden)):
                worlds += 1
                trial = states.copy()
                for index, value in zip(hidden, rest, strict=True):
                    trial[index] = value
                current = not rerun and not any(trial[i] for i in changed)
                answers.add((_verdict(trial), current))
            for name, selected in (
                ("status", {s for s, _ in answers}),
                ("receipt_current", {r for _, r in answers}),
                ("both", answers),
            ):
                if len(selected) == 1 and (not best[name] or size == len(best[name][0])):
                    best[name].append(shown)
    return best, subsets, worlds


def _late(before, after, latest, request, reply, options, pinned):
    fields = options["claim"].keys()
    old = _answer(after["attempt"], _rows(after), before)
    new = _answer(latest["attempt"], _rows(latest), before)
    changed = _pick(old, fields) != _pick(new, fields)
    stale = after["fingerprint"] != latest["fingerprint"]
    result = verify_challenge(before, request, reply, latest=latest["fingerprint"], **options)
    if (
        not stale
        or result["outcome"] != "superseded"
        or result["answer"] is not None
        or result["differences"]
    ):
        raise ValueError("expected a superseded challenge with no answer")
    try:
        _pinned_delta(before, pinned, latest["fingerprint"])
    except WireError:
        refused = True
    else:
        raise ValueError("pinned delta accepted an obsolete capture")
    return dict(
        answer_changed=changed,
        anchored=result["outcome"] == "superseded",
        blind=False,
        status_only=old["status"] != new["status"],
        fingerprint=stale,
        pinned_delta=refused,
    )


def _apply(before, mask, changes):
    """In both controls a set bit replaces one cached row in sorted name order."""
    rows = _rows(before)
    if type(mask) is not int or not 0 <= mask < 1 << len(rows):
        raise WireError("invalid job mask")
    if not isinstance(changes, list) or len(changes) != mask.bit_count():
        raise WireError("delta row count differs from mask")
    updates = iter(changes)
    for i in range(len(rows)):
        if mask & (1 << i):
            row = next(updates)
            if not isinstance(row, list) or len(row) != 3 or row == rows[i]:
                raise WireError("expected a changed raw job row")
            rows[i] = row
    return rows


def _pinned_delta(before, wire, latest):
    """Rebuild from a cached baseline and check the independently supplied latest pin."""
    if not isinstance(wire, (bytes, str)):
        raise WireError("expected pinned delta bytes or text")
    raw = wire.encode() if isinstance(wire, str) else wire
    data = decode(raw)
    if not isinstance(data, list) or len(data) != 5 or _encode(data) != raw:
        raise WireError("expected a canonical pinned delta")
    attempt, status, outcome, mask, changes = data
    rows = _apply(before, mask, changes)
    names = sorted(before["jobs"])
    run = before["run_id"]
    export = dict(
        url=f"https://github.com/{before['repository']}/actions/runs/{run}/attempts/{attempt}",
        workflowDatabaseId=before["workflow_id"],
        databaseId=run,
        headSha=before["sha"],
        attempt=attempt,
        status=status,
        conclusion=outcome,
        jobs=[
            dict(name=name, databaseId=row[0], status=row[1], conclusion=row[2])
            for name, row in zip(names, rows, strict=True)
            if row != [None, "missing", None]
        ],
    )
    restored = capture_run(export, before["sha"], names)
    if _rows(restored) != rows or restored["run_conclusion"] != outcome:
        raise WireError("noncanonical observation in delta")
    if restored["fingerprint"] != latest:
        raise WireError("delta does not match latest fingerprint")
    return restored


def _case(case, reference=None, latest=None):
    key, before, after = case["id"], case["before"], case["after"]
    old, rows = _rows(before), _rows(after)
    rerun = before["attempt"] != after["attempt"]
    changed = [i for i, row in enumerate(rows) if row != old[i]]
    if not rerun and any(old[i][1] == "completed" for i in changed):
        raise ValueError("earlier completed job changed during one attempt")
    mask = sum(1 << i for i in changed)
    change_rows = [rows[i] for i in changed]
    delta = _encode([after["attempt"], mask, change_rows])
    attempt, bits, changes = decode(delta)
    recovered = _apply(before, bits, changes)
    truth = _answer(attempt, recovered, before)
    if recovered != rows or (reference is not None and truth != reference):
        raise ValueError("conventional delta disagrees with fixture")
    pinned = _encode(
        [after["attempt"], after["run_status"], after["run_conclusion"], mask, change_rows]
    )
    if _pinned_delta(before, pinned, after["fingerprint"]) != after:
        raise ValueError("pinned delta did not reproduce the full capture")
    prior = _answer(before["attempt"], old, before)

    record = dict(
        id=key,
        jobs=len(rows),
        changed=len(changed),
        rerun=rerun,
        full_bytes=len(_encode(before)) + len(_encode(after)),
        after_bytes=len(_encode(after)),
        delta_bytes=len(delta),
        pinned_delta_bytes=len(pinned),
        queries={},
    )
    if len(rows) <= 4:
        best, subsets, worlds = _minimum(rows, changed, rerun)
        record["exhaustive"] = dict(subsets=subsets, worlds=worlds)
    for name, fields in _SCOPES.items():
        claim = _pick(prior, fields)
        answer = _pick(truth, fields)
        seal = challenge_seal(before, after, case_id=key, fields=sorted(claim))
        options = dict(case_id=key, claim=claim, expected=seal)
        request = plan_challenge(before, after, case_id=key, claim=claim)
        request_wire = _encode(request)
        reply = answer_challenge(before, after, request_wire)
        reply_wire = _encode(reply)
        ask = request["ask"]
        if (
            len(set(ask)) != len(ask)
            or not set(ask).issubset(changed)
            or reply["changed"] != mask
            or reply["rows"] != [rows[i] for i in ask]
            or reply["request"] != sha256(request_wire).hexdigest()
        ):
            raise ValueError(f"unexpected witness for {key}")
        if len(rows) <= 4 and tuple(sorted(ask)) not in best[name]:
            raise ValueError(f"insufficient or nonminimum {name} subset for {key}")

        result = verify_challenge(
            before, request_wire, reply_wire, latest=after["fingerprint"], **options
        )
        differences = sorted(k for k in fields if claim[k] != answer[k])
        if (
            result["answer"] != answer
            or result["differences"] != differences
            or result["outcome"] != ("correct" if differences else "agree")
        ):
            raise ValueError(f"challenge disagrees with raw evidence for {key}")
        unavailable = verify_challenge(before, request_wire, reply_wire, latest=None, **options)
        if (
            unavailable["outcome"] != "unavailable"
            or unavailable["answer"] is not None
            or unavailable["differences"]
        ):
            raise ValueError("missing authority returned an answer")

        # Price the identical envelope with every changed index instead. This
        # is a sizing counterfactual only. Its placeholder seal is not valid.
        every = request | {"ask": changed, "seal": "0" * 64}
        every_wire = _encode(every)
        witness = reply | {"request": sha256(every_wire).hexdigest(), "rows": change_rows}
        query = dict(
            claim=claim,
            answer=answer,
            differences=differences,
            ask=ask,
            request_bytes=len(request_wire),
            reply_bytes=len(reply_wire),
            all_request_bytes=len(every_wire),
            all_reply_bytes=len(_encode(witness)),
            binary_bytes=_budget(*map(_packed, (request, reply, every, witness))),
        )
        if latest is not None:
            query["late"] = _late(before, after, latest, request_wire, reply_wire, options, pinned)
        record["queries"][name] = query
    return record


def _delays(rows):
    scores = {}
    for method in ("anchored", "blind", "status_only", "fingerprint", "pinned_delta"):
        scores[method] = dict(
            escalations=sum(r[method] for r in rows),
            missed_superseded=sum(not r[method] for r in rows),
            missed_answer_changes=sum(not r[method] and r["answer_changed"] for r in rows),
            same_answer_escalations=sum(r[method] and not r["answer_changed"] for r in rows),
        )
    return dict(
        superseded=len(rows), changed_answers=sum(r["answer_changed"] for r in rows), methods=scores
    )


def _panel(cases, scope):
    counts, sizes, binary, rows = Counter(), Counter(), Counter(), Counter()
    late = []
    for case in cases:
        query = case["queries"][scope]
        n = len(query["ask"])
        budget = _budget(
            query["request_bytes"],
            query["reply_bytes"],
            query["all_request_bytes"],
            query["all_reply_bytes"],
        )
        packed = query["binary_bytes"]
        if n > case["changed"] or any(b["exchange"] > b["all_changes"] for b in (budget, packed)):
            raise ValueError("larger than the same-shaped all-changes exchange")
        counts.update(
            agreed=int(not query["differences"]),
            corrected=int(bool(query["differences"])),
            unavailable_withheld=1,
            empty_asks=int(n == 0),
            fewer_rows=int(n < case["changed"]),
            cheaper_than_delta=int(budget["exchange"] < case["delta_bytes"]),
            binary_cheaper_than_delta=int(packed["exchange"] < case["delta_bytes"]),
            cheaper_than_pinned_delta=int(budget["exchange"] < case["pinned_delta_bytes"]),
            binary_cheaper_than_pinned_delta=int(packed["exchange"] < case["pinned_delta_bytes"]),
            cheaper_than_full=int(budget["exchange"] < case["full_bytes"]),
        )
        rows.update(full=2 * case["jobs"], changed=case["changed"], requested=n)
        sizes.update(budget)
        sizes.update(
            full=case["full_bytes"],
            after_only=case["after_bytes"],
            bare_delta=case["delta_bytes"],
            pinned_delta=case["pinned_delta_bytes"],
        )
        binary.update(packed)
        if "late" in query:
            late.append(query["late"])
    result = dict(counts=counts, rows=rows, bytes=sizes, binary_bytes=binary)
    if late:
        result["late"] = _delays(late)
    return result


def _summary(records):
    tiny = [r["exhaustive"] for r in records if "exhaustive" in r]
    reruns = sum(r["rerun"] for r in records)
    return dict(
        pairs=len(records),
        reruns=reruns,
        updates=len(records) - reruns,
        exhaustive=dict(
            pairs=len(tiny),
            queries=len(tiny) * len(_SCOPES),
            subsets=sum(r["subsets"] for r in tiny),
            worlds=sum(r["worlds"] for r in tiny),
        ),
        panels={scope: _panel(records, scope) for scope in _SCOPES},
    )


def benchmark(*, details=False):
    plan = demo_plan()
    frozen = freeze_pilot(plan)
    reference = _proposals(plan)["reference"]
    pairs = {
        case["id"]: case
        for case in frozen["plan"]["cases"]
        if not frozen["assignments"][case["id"]]["reason"]
    }
    if pairs.keys() != reference.keys():
        raise ValueError("unexpected eligible fixture cases")
    fixture = []
    for key, case in pairs.items():
        later = None
        if key.endswith("-1"):
            successor = pairs[key[:-1] + "2"]
            if successor["before"] != case["after"]:
                raise ValueError("broken A -> B -> C fixture")
            later = successor["after"]
        fixture.append(_case(case, reference[key], later))
    generated = [_case(case) for case in _generated()]
    result = dict(
        synthetic=True,
        pilot=frozen["digest"],
        seed=_SEED,
        fixture=_summary(fixture),
        generated=_summary(generated),
    )
    if details:
        result["details"] = dict(fixture=fixture, generated=generated)
        result["by_width"] = {
            str(width): _summary([c for c in generated if c["jobs"] == width])
            for width in range(1, 17)
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--details", action="store_true", help="include every case and query budget"
    )
    print(canonical(benchmark(details=parser.parse_args().details)))
