"""Fixed checkout runs. Each letter is the state of a different required job."""

from hashlib import sha256
from itertools import product

from premisewire import canonical
from premisewire.github import capture_run

STATES = dict(
    Q="queued",
    R="in_progress",
    W="waiting",
    S="success",
    F="failure",
    T="timed_out",
    K="skipped",
    C="cancelled",
    N="neutral",
)
SHA = "a" * 40


def capture(codes, *, attempt=2, run=91, workflow=15, offset=0, selected=None, outcome=None):
    names = selected or [f"Check {i + 1:02}" for i in range(len(codes))]
    jobs = []
    for i, (code, name) in enumerate(zip(codes, names, strict=True)):
        if code == "X":
            continue
        pending = code in "QRW"
        jobs.append(
            dict(
                name=name,
                databaseId=attempt * 100 + offset + i,
                status=STATES[code] if pending else "completed",
                conclusion=None if pending else STATES[code],
            )
        )
    complete = not any(code in "QRW" for code in codes)
    default = "failure" if set(codes) & set("FT") else "success"
    raw = dict(
        databaseId=run,
        workflowDatabaseId=workflow,
        headSha=SHA,
        attempt=attempt,
        url=f"https://github.com/example/checkout/actions/runs/{run}/attempts/{attempt}",
        status="completed" if complete else "in_progress",
        conclusion=(outcome or default) if complete else None,
        jobs=jobs,
    )
    return capture_run(raw, SHA, names)


def desk(records, commits):
    return dict(mode="commits" if commits else "snapshots", captures=records)


def pairs():
    # Keep or drop each intermediate observation independently at each desk.
    for final in ("SSS", "SFS", "TSK", "KCN"):
        frames = [capture(final[:i] + "Q" * (3 - i)) for i in range(4)]
        views = []
        for a, b, commits in product((False, True), repeat=3):
            samples = [f for keep, f in zip((True, a, b, True), frames, strict=True) if keep]
            views.append(desk(samples, commits))
        for i, (left, right) in enumerate(product(views, repeat=2)):
            yield "matrix", f"{final}-{i}", left, right

    # A and B mean recorded commits on the left or right respectively.
    for name, modes, left, right in (
        ("replays", "A", "QQQ QQQ SQQ SQQ SSQ SSS SSS", "QQQ SQQ SSQ SSS"),
        ("phase_only", "", "QQQ RRQ", "QQQ QQQ"),
        ("stale_pass", "AB", "QQQ SSQ SSS", "QQQ SSQ"),
        ("late_failure", "", "QQQ SSQ SSF", "QQQ SSQ"),
        ("early_timeout", "B", "QQQ TQQ TSS", "QQQ TQQ"),
        ("partial", "B", "QQQ SQQ", "QQQ QQQ"),
        ("dual", "", "QQQ SQQ SSQ", "QQQ QQS"),
        ("no_evidence", "AB", "QQQ KCN", "QQQ KQQ"),
        ("order", "AB", "QQQ SQQ SSS", "QQQ QSQ SSS"),
        ("incompatible", "", "QQQ SQQ SSS", "QQQ QSQ SSS"),
        ("different_cuts", "", "QQQ SQQ SSS", "QQQ SSQ SSS"),
        ("known_batch", "A", "QQQ SSS", "QQQ SSQ SSS"),
        ("four", "B", "QQQQ SSSS", "QQQQ SSSS"),
        ("five", "B", "QQQQQ SSSSS", "QQQQQ SSSSS"),
        ("failure_cap", "", "QQQQQ SSSSF", "QQQQQ SSSSQ"),
        ("split_cap", "", "QQQQQQ SSSSQQ SSSSSS", "QQQQQQ SSSSSS"),
        ("sixteen", "A", "Q" * 16 + " " + "S" * 16, "Q" * 16 + " " + "S" * 16),
    ):
        a = desk([capture(x) for x in left.split()], "A" in modes)
        b = desk([capture(x) for x in right.split()], "B" in modes)
        yield "controls", name, a, b


def invalid():
    """Reject the pair even at source, before issuing a trusted context."""
    start, one, end = [capture(s) for s in ("QQQ", "SQQ", "SSS")]
    standard = [start, end]
    other = [capture(s, offset=30) for s in ("QQQ", "SSS")]
    for name, series in (
        ("too_short", [start]),
        ("null", [start, None, end]),
        ("late_opening", [one, end]),
        ("run", [start, capture("SSS", run=92)]),
        ("workflow", [start, capture("SSS", workflow=16)]),
        ("rerun", [start, capture("SSS", attempt=3)]),
        ("selection", [start, capture("SS")]),
        ("missing", [start, capture("SXQ"), end]),
        ("replacement", [start, other[1]]),
        ("regression", [start, one, start, end]),
        ("phase_regression", [start, capture("RQQ"), start]),
        ("changed_outcome", [start, one, capture("FQQ")]),
        ("wrong_fingerprint", [start, dict(end, fingerprint="0" * 64)]),
        ("wrong_derived", [start, dict(end, status="refuted")]),
        ("conflicting_identity", other),
        ("conflicting_job", [start, capture("FSQ")]),
        ("conflicting_run", [start, capture("SSS", outcome="failure")]),
    ):
        yield name, series, standard


def stamp(rows, rejects):
    return sha256(canonical([rows, rejects]).encode()).hexdigest()


if __name__ == "__main__":
    print(stamp(list(pairs()), list(invalid())))
