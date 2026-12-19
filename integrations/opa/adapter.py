"""Evaluate one approved release policy with the local OPA CLI on macOS or Linux."""

import selectors
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from premisewire import WireError
from premisewire.protocol import canonical, decode
from premisewire.review_contract import MAX_REGO

GOALS = ("review.required", "release.approved", "citation.reusable", "rerun.required")
_FACTS = {"current", "continuous", "citation"}
_LIMIT = 4096
_TIMEOUT = 5.0


def _run(binary: Path, folder: str, payload: bytes) -> bytes:
    command = [
        str(binary),
        "eval",
        "--fail",
        "--strict",
        "--strict-builtin-errors",
        "--format=values",
        "--data",
        "release.rego",
        "--stdin-input",
        "data.release.decisions",
    ]
    with subprocess.Popen(
        command,
        cwd=folder,
        env={},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    ) as child:
        try:
            deadline = monotonic() + _TIMEOUT
            # The fixed three-fact input is under 100 bytes and fits in one pipe write.
            if child.stdin.write(payload) != len(payload):
                raise WireError("incomplete OPA request")
            child.stdin.close()
            output = bytearray()
            with selectors.DefaultSelector() as ready:
                ready.register(child.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - monotonic()
                    if remaining <= 0 or not ready.select(remaining):
                        raise WireError("OPA evaluation timed out")
                    part = child.stdout.read(_LIMIT + 1 - len(output))
                    if not part:
                        break
                    output.extend(part)
                    if len(output) > _LIMIT:
                        raise WireError("OPA response too large")
            if child.wait(timeout=deadline - monotonic()):
                raise WireError("OPA evaluation failed")
            return bytes(output)
        finally:
            if child.poll() is None:
                child.kill()


class LocalOPA:
    """Callable adapter for the release examples and OPA v1.

    Trust the binary and its installation directory. The host must approve and
    pin the exact Rego bytes before invoking this callback. The private working
    directory, empty environment and bounded response reduce accidental exposure.
    They do not sandbox Rego. Only run reviewed local policies with no external
    calls or dependencies. The host retains responsibility for authorization.
    """

    def __init__(self, executable: Path):
        try:
            self._binary = Path(executable).resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise WireError("OPA executable unavailable") from exc

    def __call__(self, policy: bytes, facts: dict) -> dict[str, str]:
        if type(policy) is not bytes or not 1 <= len(policy) <= MAX_REGO:
            raise WireError("expected approved Rego bytes")
        if type(facts) is not dict:
            raise WireError("expected three interval facts")
        row = facts.copy()
        if row.keys() != _FACTS or any(
            type(v) is not str or v not in ("yes", "no", "unknown") for v in row.values()
        ):
            raise WireError("invalid interval fact")
        try:
            with TemporaryDirectory() as folder:
                (Path(folder) / "release.rego").write_bytes(policy)
                output = _run(self._binary, folder, canonical([row]).encode())
        except (OSError, subprocess.SubprocessError):
            raise WireError("OPA evaluation failed") from None

        # Values format preserves JSON types. Require one query value containing
        # one row, even when a string could itself be parsed as JSON.
        match decode(output):
            case [[dict() as answers]] if answers.keys() == set(GOALS):
                if all(
                    status in ("supported", "refuted", "unknown", "conflict")
                    for status in answers.values()
                ):
                    return {goal: answers[goal] for goal in GOALS}
        raise WireError("expected exactly four OPA release decisions")
