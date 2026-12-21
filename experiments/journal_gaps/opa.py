"""Compare verdict and evidence histories with an independent Rego application."""

import json
import subprocess
import sys
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from premisewire import analyze_gaps, canonical

from ..journal.schedules import require
from .cases import fingerprint, samples

POLICY = Path(__file__).with_name("checkout.rego")


def _groups(journal):
    events = {e.id: dict(id=e.id, **asdict(e)) for e in journal.events}
    groups = [
        dict(kind=row["kind"], events=[events[k] for k in row["events"]])
        for row in journal.boundaries
    ]
    require(
        sum(len(g["events"]) for g in groups if g["kind"] == "gap") <= 4,
        "the independent policy handles at most four events in gaps per desk",
    )
    return groups


def run(binary):
    rows = list(samples())
    require(
        fingerprint(rows) == "03b381a634ca3b7636fb7a1facbcf9dc3ead312b9caf1b926f447a835617fe74",
        "expected the original study inputs",
    )
    histories, pairs = {}, []
    cases = [c for sample, c in rows if sample in ("prior", "matrix")]
    for case in cases:
        for desk in (case.left, case.right):
            if desk.pin not in histories:
                histories[desk.pin] = _groups(desk)
        pairs.append([case.left.pin, case.right.pin])

    # OPA receives the raw histories and opaque pair keys. It assigns its own
    # save positions and computes complete active sets without Python labels.
    payload = canonical(dict(histories=histories, pairs=pairs)).encode()
    command = [
        binary,
        "eval",
        "--fail",
        "--strict",
        "--strict-builtin-errors",
        "--format",
        "raw",
        "--stdin-input",
        "--data",
        str(POLICY),
        "data.gap_checkout.check",
    ]
    results = json.loads(subprocess.check_output(command, input=payload, timeout=90))
    require(len(results) == len(cases) == 1796, "missing checkout answers")
    for c, reference in zip(cases, results, strict=True):
        report = analyze_gaps(
            c.left, c.right, c.goal, left_target=c.left.pin, right_target=c.right.pin
        )
        actual = {key: report[key] for key in ("verdict", "evidence")}
        require(canonical(actual) == canonical(reference), f"Rego differs on {c.name}")
    return dict(
        desks=len(histories),
        pairs=len(cases),
        input_sha256=sha256(payload).hexdigest(),
        results_sha256=sha256(canonical(results).encode()).hexdigest(),
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Pass the path to a local OPA executable")
    print(canonical(run(sys.argv[1])))
