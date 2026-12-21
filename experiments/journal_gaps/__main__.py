"""Compare the two readers with exhaustive replay and a single-save shortcut."""

from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from subprocess import run

from premisewire import analyze_gaps, canonical, compare_journals, verify_gap_analysis

from ..journal.schedules import require
from .cases import fingerprint, samples
from .oracle import Worlds, comparison

STAMP = "03b381a634ca3b7636fb7a1facbcf9dc3ead312b9caf1b926f447a835617fe74"


def _check(case, totals):
    a, b = Worlds(case.left), Worlds(case.right)
    pins = dict(left_target=case.left.pin, right_target=case.right.pin)
    args = case.left, case.right, case.goal
    report = analyze_gaps(*args, **pins)
    data = canonical(report).encode()
    require(canonical(verify_gap_analysis(data, *args, **pins)).encode() == data, case.name)
    observed = compare_journals(*args, **pins)
    require({k: observed[k] for k in case.expected} == case.expected, case.name)
    sizes = dict(left=a.schedules, right=b.schedules)
    schedules = {k: n if n <= 256 else None for k, n in sizes.items()}
    capped = None in schedules.values()
    expected = dict(
        format="premisewire/journal-gaps/1", observed=observed, limit=256, schedules=schedules
    )
    for axis in ("evidence", "verdict"):
        counts = comparison(getattr(a, axis), getattr(b, axis))
        gold = counts["result"]
        before = case.expected[axis]["result"]
        after = report[axis]["result"]
        expected[axis] = (
            dict(result=before, left=None, right=None, shared=None) if capped else counts
        )
        require(after in ("uncertain", gold), f"false certainty for {case.name} {axis}")
        # Treating gaps as atomic preserves precisely the observed changes.
        shortcut = "same" if case.expected[axis]["first"] is None else "different"
        totals[axis].update(
            uncertain_before=before == "uncertain",
            resolved_same=before == "uncertain" and after == "same",
            resolved_different=before == "uncertain" and after == "different",
            ambiguous=gold == "uncertain",
            missed_at_limit=after == "uncertain" and gold != "uncertain",
            atomic_false_match=shortcut == "same" and gold == "different",
            atomic_false_alarm=shortcut == "different" and gold == "same",
            atomic_unjustified_match=shortcut == "same" and gold == "uncertain",
            atomic_unjustified_alarm=shortcut == "different" and gold == "uncertain",
        )
    require(data == canonical(expected).encode(), f"wrong analysis for {case.name}")
    totals["pairs"].update(
        comparisons=1,
        capped=capped,
        bytes=len(data),
        comparison_bytes=len(canonical(observed).encode()),
        with_gap=bool(observed["left"]["gaps"] or observed["right"]["gaps"]),
    )

    def desk(journal):
        return dict(receiver=journal.receiver, update=journal.update().hex())

    return dict(
        policy=asdict(case.policy),
        goal=case.goal,
        left=desk(case.left),
        right=desk(case.right),
        pins=pins,
        packet=data.decode(),
    )


def study():
    pairs = list(samples())
    require(fingerprint(pairs) == STAMP, "inputs differ from the fixed plan")
    scores = defaultdict(lambda: defaultdict(Counter))
    digest = sha256()
    rows = []
    for group, case in pairs:
        row = _check(case, scores[group])
        rows.append(row)
        digest.update(row["packet"].encode() + b"\n")
    worker = Path(__file__).with_name("peer.mjs")
    result = run(
        ["node", str(worker)], input=canonical(rows).encode(), capture_output=True, timeout=120
    )
    require(result.returncode == 0, result.stderr[:1200].decode(errors="replace"))
    require(int(result.stdout) == len(rows), "incomplete Node checks")
    return dict(samples=scores, verified=len(rows), packet_digest=digest.hexdigest(), inputs=STAMP)


if __name__ == "__main__":
    print(canonical(study()))
