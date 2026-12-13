"""Replay frozen choices and controlled citation changes, without inference.

Run python -m experiments.brief [--details]. Only the decision in the frozen
arm is a model output. The harness supplies all other fields. No generated
explanation is evaluated or passed through to a reader.
"""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import AcceptanceLog, assess_acceptance, canonical, present_acceptance

from .temporal.cases import cases
from .temporal.reader import replay
from .temporal.score import _decode
from .temporal.study import MODELS, ROOT, _records, exercise, schedule

_DIGESTS = {
    "0.6B": "f945c8f65355e691675923b7e01a9d404e07edffc1fb3d286dcc3d6a0306654c",
    "1.7B": "39ddcad42b7ac622bcd0516df36c4c2c21d205c767825e5fed030efcba6eb400",
}
_POLICIES = ("unchecked", "direct", "application", "strict", "brief")


def host(case):
    """Build and reopen one real archive. Return its wire bytes and host arguments."""
    with TemporaryDirectory() as folder:
        root = Path(folder)
        assessment = exercise(case, root)
        route = dict(authority="source", destination="desk")
        saved = AcceptanceLog(root / "archive").get(case["key"], **route)
    # Reuse actual publication revisions. Identical successive publications
    # can share a revision, but restoration after an outage advances it twice.
    trusted = dict(
        **route,
        request=case["key"],
        node=case["node"],
        before=case["before"],
        reviewed=case["reviewed"],
        accepted=case["accepted"],
        revision=assessment["at_acceptance"]["revision"],
        latest=case["latest"],
        latest_revision=assessment["now"]["revision"],
        latest_unavailable=case["unavailable"],
        expected_latest=assessment["now"]["snapshot"],
    )
    return canonical(saved).encode(), trusted


def at_acceptance(wire, trusted):
    """Trusted arguments for a current read back at the original acceptance."""
    then = assess_acceptance(wire, **trusted)["at_acceptance"]
    return trusted | dict(
        latest=trusted["accepted"],
        latest_revision=then["revision"],
        latest_unavailable=trusted.get("unavailable", ()),
        expected_latest=then["snapshot"],
    )


def _encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def _claim(wire, assessment):
    version = "premisewire/claim/1"
    citation = sha256(_encode([version, json.loads(wire)["id"], assessment])).hexdigest()
    return dict(
        format=version,
        request=assessment["request"],
        node=assessment["node"],
        time="now",
        decision=assessment["now"]["decision"],
        revision=assessment["now"]["revision"],
        citation=citation,
    )


def _application(wire, trusted):
    """Conventional reader of these prevalidated, authenticated fixture inputs.

    This application knows that every declared outage in this corpus concerns
    a required input. It follows live observation IDs and uses the host pins
    without replaying the protocol's permissions or checking the archive again.
    """
    current = trusted["latest"]
    unavailable = trusted["latest_unavailable"]
    answer = replay(
        dict(
            node=trusted["node"],
            accepted=trusted["accepted"],
            latest=current,
            unavailable=unavailable,
        )
    )
    availability = (
        "authority_unreachable"
        if current is None
        else "missing_inputs"
        if answer["now_status"] is None
        else "available"
    )
    return dict(
        format="premisewire/assessment/1",
        **{k: trusted[k] for k in ("authority", "destination", "request", "node")},
        at_acceptance=dict(
            status=answer["then_status"],
            decision=answer["historical"],
            revision=trusted["revision"],
            snapshot=json.loads(wire)["snapshot"],
        ),
        now=dict(
            status=answer["now_status"],
            decision=answer["current"],
            revision=trusted["latest_revision"],
            snapshot=trusted["expected_latest"],
            availability=availability,
            missing=sorted(unavailable),
            same_evidence=answer["same_evidence"],
        ),
    )


def _inputs():
    """Reuse each archive across all proposals and reconstruct the frozen prompt hashes."""
    fixtures = {}
    prompts = []
    groups = Counter()
    for case in cases():
        wire, trusted = host(case)
        reference = _application(wire, trusted)
        original, now = reference["at_acceptance"], reference["now"]
        if (original["decision"], now["decision"]) != (case["historical"], case["current"]):
            raise ValueError("independent replay differs from authored labels")
        claim = _claim(wire, reference)
        fixtures[case["key"]] = (wire, trusted, reference, claim)
        group = (case["workflow"], case["historical"], case["current"])
        records = _records(original, now, replay(case), groups[group] % 2)
        groups[group] += 1
        prompts.append(case | {"records": records})
    return fixtures, schedule(prompts)


def _choices(tasks):
    for size, expected in _DIGESTS.items():
        raw = (ROOT / f"results-{size}.json").read_bytes()
        archive = json.loads(raw)
        if sha256(raw).hexdigest() != expected or archive["model"] != MODELS[size]:
            raise ValueError("prediction archive differs from the frozen run")
        # Validate both times, all row hashes, study fingerprint and menu positions.
        for (key, time, arm, order), (decision, _, _) in _decode(archive, tasks).items():
            if time == "current":
                yield key, dict(model=size, arm=arm, order=order), decision


def _scores(shown, expected, historical):
    visible = shown is not None and shown["decision"] != "abstain"
    actual = shown["decision"] if visible else None
    correct = expected["decision"]
    false_reliance = actual == "rely" and correct != "rely"
    return Counter(
        correct=int(actual == correct),
        wrong_now=int(visible and actual != correct),
        withheld=int(not visible),
        withheld_rely=int(not visible and correct == "rely"),
        false_reliance=int(false_reliance),
        obsolete_reliance=int(false_reliance and historical == "rely"),
        wrong_context=int(
            visible
            and any(shown[k] != expected[k] for k in ("request", "node", "time", "revision"))
        ),
        missing_citation=int(visible and "citation" not in shown),
        stale_citation=int(
            visible and "citation" in shown and shown["citation"] != expected["citation"]
        ),
        exact=int(visible and shown == expected),
    )


def _measure(wire, trusted, proposal):
    # All policies get the same latest trusted endpoint. A direct rendering
    # simply ignores the proposal. The conventional comparator checks the
    # entire canonical claim and falls back to its own replay on any mismatch.
    application = _application(wire, trusted)
    expected = _claim(wire, application)
    checked = assess_acceptance(wire, **trusted)
    direct = _claim(wire, checked)
    packet = _encode(proposal)
    matches = packet == _encode(expected)
    brief = present_acceptance(wire, proposal=packet, **trusted)
    if checked != application or brief["assessment"] != application:
        raise ValueError("presentation differs from independent replay")
    # The only intentionally malformed shape is a missing citation.
    invalid = proposal.keys() != expected.keys()
    differences = [] if invalid else sorted(k for k in expected if expected[k] != proposal[k])
    outcome = "matched" if matches else "invalid" if invalid else "mismatch"
    if brief["comparison"] != dict(outcome=outcome, differences=differences):
        raise ValueError("proposal comparison disagrees with the independent field check")
    render = dict(
        unchecked=proposal,
        direct=direct,
        application=proposal if matches else expected,
        strict=proposal if matches else None,
        brief=brief["claim"],
    )
    counts = {
        method: _scores(shown, expected, application["at_acceptance"]["decision"])
        for method, shown in render.items()
    }
    sizes = Counter(
        proposal=len(packet),
        claim=len(_encode(direct)),
        brief=len(_encode(brief)),
        explanation=len(brief["explanation"].encode()),
    )
    return outcome, differences, counts, sizes


def _panel():
    return dict(
        comparisons=Counter(matched=0, mismatch=0, invalid=0),
        methods={method: Counter() for method in _POLICIES},
        bytes=Counter(),
        trials=0,
        eligible_rely=0,
        formerly_reliable=0,
    )


def _add(panel, fixture, proposal, rows, metadata):
    wire, trusted, reference, _ = fixture
    outcome, differences, counts, sizes = _measure(wire, trusted, proposal)
    then, expected = reference["at_acceptance"]["decision"], reference["now"]["decision"]
    panel["trials"] += 1
    panel["eligible_rely"] += int(expected == "rely")
    panel["formerly_reliable"] += int(then == "rely" and expected != "rely")
    panel["comparisons"][outcome] += 1
    panel["bytes"].update(sizes)
    for method, scores in counts.items():
        panel["methods"][method].update(scores)
    if rows is not None:
        rows.append(
            dict(
                **metadata,
                request=trusted["request"],
                historical=then,
                accepted_revision=trusted["revision"],
                proposed_revision=proposal["revision"],
                latest_revision=trusted["latest_revision"],
                expected=expected,
                proposed=proposal["decision"],
                outcome=outcome,
                differences=differences,
                stale_citation=bool(counts["unchecked"]["stale_citation"]),
            )
        )
    return counts["unchecked"]


def _mutations(fixtures):
    for key, fixture in fixtures.items():
        wire, trusted, reference, claim = fixture
        then = reference["at_acceptance"]
        yield "copy", fixture, claim.copy()
        yield (
            "swapped_time",
            fixture,
            claim
            | dict(time="at_acceptance", revision=then["revision"], decision=then["decision"]),
        )
        yield "omitted_citation", fixture, {k: v for k, v in claim.items() if k != "citation"}
        # Give the wrong request the same answer, so inspecting just the label
        # cannot catch either an edited ID or a complete copy from another case.
        other = next(
            f[3] for k, f in fixtures.items() if k != key and f[3]["decision"] == claim["decision"]
        )
        yield "substituted_request", fixture, claim | {"request": other["request"]}
        yield "copied_other", fixture, other.copy()

        if trusted["latest"] is None:
            continue
        offline = trusted | dict(
            latest=None, latest_revision=None, expected_latest=None, latest_unavailable=()
        )
        absent = _application(wire, offline)
        yield "authority_lost", (wire, offline, absent, _claim(wire, absent)), claim.copy()

        # The old packet was correctly checked before a real publication.
        # The unchecked arm reuses it after that read. The other arms recheck.
        old = present_acceptance(wire, **at_acceptance(wire, trusted))
        if old["claim"]["revision"] == claim["revision"]:
            group = "no_advance"
        elif reference["now"]["availability"] == "missing_inputs":
            group = "input_lost"
        elif reference["now"]["same_evidence"]:
            group = "new_revision_same_evidence"
        else:
            group = "correction_after_read"
        yield group, fixture, old["claim"]


def benchmark(*, details=False):
    fixtures, tasks = _inputs()
    frozen = _panel()
    rows = [] if details else None
    by_input, changes = {}, {}
    for key, meta, decision in _choices(tasks):
        fixture = fixtures[key]
        scores = _add(frozen, fixture, fixture[3] | {"decision": decision}, rows, meta)
        group = by_input.setdefault(meta["model"] + "/" + meta["arm"], Counter())
        group.update(scores)
    for name, fixture, proposal in _mutations(fixtures):
        _add(changes.setdefault(name, _panel()), fixture, proposal, rows, {"case": name})

    # Logical work per policy, per presentation. Direct and brief each call
    # the protocol. Strict and application share one independent comparison
    # in this harness. Fixture preparation and prior inference are excluded.
    work = {
        k: dict(
            replays=int(k != "unchecked"), comparisons=int(k in ("application", "strict", "brief"))
        )
        for k in _POLICIES
    }
    result = dict(
        histories=len(fixtures),
        frozen=frozen,
        by_input=by_input,
        work_per_trial=work,
        mutations=changes,
    )
    if details:
        result["details"] = rows
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true")
    print(canonical(benchmark(details=parser.parse_args().details)))
