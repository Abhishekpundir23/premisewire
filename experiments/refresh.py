"""Recheck a delayed answer on synthetic A -> B -> C job histories.

Run PYTHONPATH=src python -m experiments.refresh [--details]. The proposal
reuses A's verdict and assumes A's receipt remains current. Compare checked
answers to the same proposal at B and C, both relative to A. Route a case
for review when a selected field changes. This is a policy simulation.
No reviewer behavior, elapsed time or actual network traffic is measured.

All costs are additional to the cached A -> B challenge and full A capture.
Refresh sends one packet. Restart sends the new request and reply. The two
pinned one-way controls disclose all changed rows plus run metadata. Their
binary encoding uses a 16-bit mask and PWW1 job tags for both the workflow
and changes. The workflow entry carries the 64-bit attempt in the ID slot.
The B -> C control needs the complete B capture as well as A. Local proposals,
independent pins, planner reads, transport framing and retry costs are excluded.
The three field panels reuse the same cases. Withheld probes are counted
separately from current-answer routing and byte totals.
"""

import argparse
from collections import Counter
from random import Random

from premisewire import WireError, canonical
from premisewire.challenge import answer_challenge, challenge_seal, plan_challenge, verify_challenge
from premisewire.challenge_binary import _pack_row, _read_rows
from premisewire.github import capture_run, compare_runs
from premisewire.pilot import freeze_pilot
from premisewire.pilot_demo import demo_plan
from premisewire.refresh import (
    pack_refresh,
    refresh_challenge,
    refresh_seal,
    unpack_refresh,
    verify_refresh,
)

from .challenge import _SCOPES, _answer, _capture, _encode, _packed, _pick, _pinned_delta, _rows

_SEED = 19004


def _fixture(frozen):
    cases = {
        c["id"]: c for c in frozen["plan"]["cases"] if not frozen["assignments"][c["id"]]["reason"]
    }
    for i in range(1, 10):
        key = f"run-{i:02}"
        first, second = cases[key + "-1"], cases[key + "-2"]
        if first["after"] != second["before"]:
            raise ValueError("pilot captures are not linked")
        yield key + "-1", first["before"], first["after"], second["after"]


def _running(record):
    """All required jobs have finished while an unrelated step is still running."""
    run = record["run_id"]
    export = dict(
        databaseId=run,
        workflowDatabaseId=record["workflow_id"],
        url=f"https://github.com/{record['repository']}/actions/runs/{run}/attempts/1",
        headSha=record["sha"],
        attempt=1,
        status="in_progress",
        conclusion=None,
        jobs=[
            dict(name=k, databaseId=v["id"], status=v["status"], conclusion=v["conclusion"])
            for k, v in record["jobs"].items()
        ],
    )
    return capture_run(export, record["sha"], list(record["jobs"]))


def _generated():
    """Eight fixed scenarios per width. Randomize the position of the pivotal job."""
    rng = Random(_SEED)
    for width in range(1, 17):
        i = rng.randrange(width)
        passed = ["success"] * width
        queued = ["queued"] * width
        active = ["in_progress"] * width
        pending = passed[:i] + ["in_progress"] + passed[i + 1 :]
        failed = passed[:i] + ["failure"] + passed[i + 1 :]
        first = active[:i] + ["success"] + active[i + 1 :]
        strata = (
            ("progress", queued, passed[:i] + ["queued"] + passed[i + 1 :], pending),
            ("finish", queued, pending, passed),
            ("block", queued, pending, failed),
            ("citation", queued, active, first),
            ("workflow", queued, passed, passed),
            ("repeat", passed, passed, passed),
            ("regress", passed, passed, failed),
            ("recover", failed, failed, passed),
        )
        for j, (label, initial, middle, final) in enumerate(strata):
            run = 8_200_000 + width * 10 + j
            rerun = label in ("repeat", "regress", "recover")
            a = _capture(run, 1, initial)
            b = _capture(run, 2 if rerun else 1, middle)
            c = _capture(run, 3 if rerun else 1, final)
            if label == "workflow":
                b = _running(b)
            # A fourth publication appears between the two reads of C.
            # Repeat keeps the same joint answer under yet another attempt.
            flip = final == passed and label != "repeat"
            d = _capture(run, c["attempt"] + 1, failed if flip else passed)
            yield f"{label}-{width:02}", a, b, c, d


def _raw(a, current):
    return _answer(current["attempt"], _rows(current), a)


def _pack_delta(data):
    """Experiment-only control. The caller knows the case and has a trusted pin."""
    attempt, status, conclusion, mask, rows = data
    if type(mask) is not int or not 0 <= mask < 2**16 or mask.bit_count() != len(rows):
        raise WireError("invalid packed delta mask or count")
    if attempt is None:
        raise WireError("expected an attempt in the workflow row")
    header = mask.to_bytes(2, "big") + _pack_row([attempt, status, conclusion])
    return header + b"".join(map(_pack_row, rows))


def _unpack_delta(wire):
    if not isinstance(wire, bytes) or len(wire) < 11:
        raise WireError("truncated packed delta")
    mask = int.from_bytes(wire[:2], "big")
    run, *changes = _read_rows(wire[2:], 1 + mask.bit_count())
    data = [*run, mask, changes]
    if _pack_delta(data) != wire:
        raise WireError("noncanonical packed delta")
    return data


def _delta(base, c):
    old, new = _rows(base), _rows(c)
    indices = [i for i, row in enumerate(new) if old[i] != row]
    mask = sum(1 << i for i in indices)
    data = [c["attempt"], c["run_status"], c["run_conclusion"], mask, [new[i] for i in indices]]
    wire, packed = _encode(data), _pack_delta(data)
    decoded = _encode(_unpack_delta(packed))
    recovered = _pinned_delta(base, wire, c["fingerprint"])
    if decoded != wire or recovered != c or _pinned_delta(base, decoded, c["fingerprint"]) != c:
        raise ValueError("pinned update differs from the full capture")
    return recovered, dict(rows=len(indices), json_bytes=len(wire), binary_bytes=len(packed))


def _exchange(a, target, case_id, claim):
    expected = challenge_seal(a, target, case_id=case_id, fields=sorted(claim))
    request = plan_challenge(a, target, case_id=case_id, claim=claim)
    reply = answer_challenge(a, target, _encode(request))
    resolution = verify_challenge(
        a,
        _encode(request),
        _encode(reply),
        case_id=case_id,
        claim=claim,
        expected=expected,
        latest=target["fingerprint"],
    )
    if resolution["answer"] != _pick(_raw(a, target), claim):
        raise ValueError("challenge disagrees with raw job evidence")
    return request, reply, expected, resolution


def _withheld(check, b, c, newer):
    stale, current = b["fingerprint"], c["fingerprint"]
    probes = {
        "stale_open": (stale, current, "superseded"),
        "offline_open": (None, current, "unavailable"),
        "offline_close": (current, None, "unavailable"),
    }
    if newer is not None:
        calls = []

        def advance():
            calls.append(1)
            return newer["fingerprint"]

        probes["changed_during_check"] = (current, advance, "superseded")
    for name, (start, end, outcome) in probes.items():
        result = check(opened=start, latest=end)
        if (
            result["outcome"] != outcome
            or result["answer"] is not None
            or result["exchange"] is not None
            or result["differences"]
            or result["changed_fields"]
            or result["reused"]
        ):
            raise ValueError(f"unexpected disclosure during {name}")
    if newer is not None and len(calls) != 1:
        raise ValueError("expected a single last read of the authority")
    return list(probes)


def _query(key, a, b, c, newer, claim, expected, deltas):
    request, reply, seal, previous = _exchange(a, b, key, claim)
    fresh, witness, _, replay = _exchange(a, c, key, claim)
    renewal = refresh_seal(a, b, c, case_id=key, fields=sorted(claim))
    packet = refresh_challenge(a, b, c, _encode(request))
    wire, packed = _encode(packet), pack_refresh(packet)
    if _encode(unpack_refresh(packed)) != wire:
        raise ValueError("binary refresh changed the JSON packet")

    def check(*, opened, latest):
        return verify_refresh(
            a,
            _encode(request),
            _encode(reply),
            wire,
            case_id=key,
            claim=claim,
            expected=seal,
            renewal=renewal,
            opened=opened,
            latest=latest,
        )

    result = check(opened=c["fingerprint"], latest=c["fingerprint"])
    old, now = previous["answer"], replay["answer"]
    changed = sorted(k for k in claim if old[k] != now[k])
    # A row is reusable only if it was actually disclosed at the same index.
    cached = dict(zip(request["ask"], reply["rows"], strict=True))
    required = dict(zip(fresh["ask"], witness["rows"], strict=True))
    reused = [i for i, row in required.items() if cached.get(i) == row]
    if (
        packet["ask"] != fresh["ask"]
        or packet["rows"] != [None if i in reused else row for i, row in required.items()]
        or result["reused"] != reused
        or result["exchange"] != dict(request=fresh, reply=witness)
        or result["changed_fields"] != changed
        or result["answer"] != _pick(expected, claim)
        or any(result[k] != replay[k] for k in ("answer", "differences", "outcome"))
    ):
        raise ValueError(f"refresh differs from a full restart on {key}")
    routes = dict(
        refresh=bool(result["changed_fields"]),
        restart=old != now,
        pinned_ac=old != _pick(deltas["pinned_ac"], claim),
        pinned_bc=old != _pick(deltas["pinned_bc"], claim),
        always=True,
        blind=False,
    )
    return dict(
        claim=claim,
        previous=old,
        answer=now,
        changed_fields=changed,
        previous_ask=request["ask"],
        ask=fresh["ask"],
        reused=reused,
        routes=routes,
        refresh=dict(
            rows=len(required) - len(reused), json_bytes=len(wire), binary_bytes=len(packed)
        ),
        restart=dict(
            rows=len(required),
            json_bytes=len(_encode(fresh)) + len(_encode(witness)),
            binary_bytes=_packed(fresh) + _packed(witness),
        ),
        withheld=_withheld(check, b, c, newer),
    )


def measure(case_id, before, reviewed, current, *, newer=None):
    """Measure one linked triple. Optional D tests a further change while checking C."""
    a, b, c = before, reviewed, current
    if newer is not None and compare_runs(c, newer)["kind"] == "replay":
        raise ValueError("a racing publication must differ from C")
    full = compare_runs(a, c)
    expected = _raw(a, c)
    if expected != dict(status=full["after"]["status"], receipt_current=full["receipt_current"]):
        raise ValueError("raw observations disagree with A to C replay")
    ac, pinned_ac = _delta(a, c)
    bc, pinned_bc = _delta(b, c)
    deltas = dict(pinned_ac=_raw(a, ac), pinned_bc=_raw(a, bc))
    prior = _raw(a, a)
    queries = {
        scope: _query(case_id, a, b, c, newer, _pick(prior, fields), expected, deltas)
        for scope, fields in _SCOPES.items()
    }
    return dict(
        id=case_id,
        jobs=len(a["jobs"]),
        attempts=[item["attempt"] for item in (a, b, c)],
        different_evidence=not _raw(b, c)["receipt_current"],
        pinned_ac=pinned_ac,
        pinned_bc=pinned_bc,
        queries=queries,
    )


def _panel(records, scope):
    costs = {name: Counter() for name in ("refresh", "restart", "pinned_ac", "pinned_bc")}
    routing, withheld, counts = {}, Counter(), Counter()
    for record in records:
        query = record["queries"][scope]
        for name, total in costs.items():
            total.update(query[name] if name in query else record[name])
        withheld.update(query["withheld"])
        changed = bool(query["changed_fields"])
        for method, escalate in query["routes"].items():
            routing.setdefault(method, Counter()).update(
                escalations=int(escalate),
                missed_corrections=int(changed and not escalate),
                unnecessary_escalations=int(escalate and not changed),
            )
        refresh, restart = query["refresh"], query["restart"]
        counts.update(
            changed=int(changed),
            unchanged=int(not changed),
            unchanged_new_evidence=int(not changed and record["different_evidence"]),
            reused_rows=len(query["reused"]),
            any_reuse=int(bool(query["reused"])),
            zero_new_rows=int(not refresh["rows"]),
            smaller_json=int(refresh["json_bytes"] < restart["json_bytes"]),
            smaller_binary=int(refresh["binary_bytes"] < restart["binary_bytes"]),
        )
        for method in ("pinned_ac", "pinned_bc"):
            for codec in ("binary", "json"):
                field = codec + "_bytes"
                counts[f"smaller_{codec}_than_{method}"] += int(
                    refresh[field] < record[method][field]
                )
    return dict(counts=counts, costs=costs, routing=routing, withheld=withheld)


def summarize(records):
    """Aggregate per-field panels, keeping cases distinct from repeated policy probes."""
    records = list(records)
    counts = Counter(status_only=0, citation_only=0, both_changed=0, unchanged=0)
    for record in records:
        changed = record["queries"]["both"]["changed_fields"]
        category = {
            (): "unchanged",
            ("status",): "status_only",
            ("receipt_current",): "citation_only",
            ("receipt_current", "status"): "both_changed",
        }
        counts[category[tuple(changed)]] += 1
    return dict(
        triples=len(records),
        transitions=counts,
        panels={scope: _panel(records, scope) for scope in _SCOPES},
    )


def study(triples, *, details=False):
    """Pass an iterable of (case_id, A, B, C) tuples, optionally adding a fifth D capture."""
    records = []
    for key, a, b, c, *rest in triples:
        if len(rest) > 1:
            raise ValueError("expected three or four observations")
        records.append(measure(key, a, b, c, newer=rest[0] if rest else None))
    result = summarize(records)
    if details:
        result["records"] = records
    return result


def benchmark(*, details=False):
    frozen = freeze_pilot(demo_plan())
    return dict(
        synthetic=True,
        pilot=frozen["digest"],
        seed=_SEED,
        fixture=study(_fixture(frozen), details=details),
        generated=study(_generated(), details=details),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--details", action="store_true", help="include per-sequence observations and costs"
    )
    print(canonical(benchmark(details=parser.parse_args().details)))
