"""Compare a warm OPA service on a private Unix socket with a prepared table.

Use a trusted OPA v1 executable on macOS or Linux. Each pinned policy gets one
server and one HTTP/1.1 connection. Startup is excluded, local HTTP is included.
"""

import argparse
import socket
import subprocess
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from math import ceil
from pathlib import Path
from stat import S_IMODE
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from premisewire import canonical
from premisewire.protocol import decode

from ..contracts.scenarios import PINS, files, fixture, plans
from . import cost

_METHODS = ("opa", "prepared")
_REPEATS = 4
_TIMEOUT = 5


def _connect(child, path):
    deadline = monotonic() + _TIMEOUT
    while child.poll() is None and monotonic() < deadline:
        stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            stream.settimeout(_TIMEOUT)
            stream.connect(str(path))
            if S_IMODE(path.stat().st_mode) != 0o600:
                raise ValueError("expected a private OPA socket")
            client = HTTPConnection("localhost")
            client.auto_open = False  # Never fall back to TCP or silently reconnect.
            client.sock = stream
            return client
        except (FileNotFoundError, ConnectionRefusedError):
            stream.close()
            sleep(0.01)
        except BaseException:
            stream.close()
            raise
    raise RuntimeError("OPA did not start on the private socket")


def _query(client, facts):
    body = canonical({"input": [facts]}).encode()
    client.request("POST", "/v1/data/release/decisions", body, {"Content-Type": "application/json"})
    with client.getresponse() as response:
        data = response.read(4097)
        if response.version != 11 or response.will_close or client.sock is None:
            raise ValueError("expected one persistent HTTP/1.1 connection")
        if response.status == 200 and len(data) <= 4096:
            match decode(data):
                case {"result": [dict() as answers]}:
                    return answers  # Both callers validate the exact goals and statuses.
    raise ValueError("expected one OPA decision row")


@contextmanager
def _service(binary, source):
    # Keep the absolute address shorter than the macOS sockaddr_un path limit.
    with TemporaryDirectory(dir="/tmp", prefix="pw-") as folder:
        path = Path(folder) / "opa.sock"
        (path.parent / "release.rego").write_bytes(source)
        command = [
            str(binary.resolve(strict=True)),
            "run",
            "--server",
            "--skip-version-check",
            "--log-level",
            "error",
            "--addr",
            f"unix://{path}",
            "--unix-socket-perm",
            "600",
            "release.rego",
        ]
        with subprocess.Popen(command, cwd=folder, env={}, stdin=subprocess.DEVNULL) as child:
            try:
                with closing(_connect(child, path)) as client:

                    def evaluate(raw, facts):
                        if raw != source:
                            raise ValueError("policy differs from running OPA service")
                        return _query(client, facts)

                    yield evaluate
            finally:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=_TIMEOUT)
                    except subprocess.TimeoutExpired:
                        child.kill()


def _row(version, trials, store, evaluate):
    source = store[PINS[version]["rego"]]
    probe = dict(current="yes", continuous="yes", citation="no")
    if evaluate(source, probe) != fixture(source, probe):
        raise ValueError("OPA warm-up differs from expected policy")
    row, binding, raw, handle = cost._setup(version, store, evaluate)
    loaded = tuple({**store, binding["artifact"]: value}.__getitem__ for value in (raw, handle))
    batch = []
    for trial in trials:
        expected = dict(cost._direct(trial), table=binding)
        if (
            expected["action"] != "checked"
            or [a["status"] for a in expected["answers"]] != trial.expected
        ):
            raise ValueError("trusted lookup differs from held-out history labels")
        batch.append((cost._readers(trial, binding, loaded, evaluate), expected))

    first, expected = batch[0]
    for key in _METHODS:
        cost._sample(first[key], expected)
    samples = {key: [] for key in _METHODS}
    medians = {key: [] for key in _METHODS}
    for repeat in range(_REPEATS):
        for i, (readers, expected) in enumerate(batch):
            # Each method goes first 36 times per pass and twice per history.
            order = _METHODS if (i + repeat) % 2 == 0 else _METHODS[::-1]
            for key in order:
                samples[key].append(cost._sample(readers[key], expected))
        for key in _METHODS:
            medians[key].append(int(median(samples[key][-len(batch) :])))
    row["repeat_median_ns"] = medians
    row["median_ns"] = {k: int(median(v)) for k, v in samples.items()}
    row["p95_ns"] = {k: sorted(v)[ceil(0.95 * len(v)) - 1] for k, v in samples.items()}
    return row


def measure(opa):
    store = files()
    groups = {v: [] for v in PINS}
    for trial in plans():
        if trial.scenario == "aligned":
            groups[trial.version].append(trial)
    histories = [t.after["digest"] for t in groups["v1"]]
    if (
        len(histories) != cost._HISTORIES
        or len(set(histories)) != cost._HISTORIES
        or histories != [t.after["digest"] for t in groups["v2"]]
    ):
        raise ValueError("expected paired held-out histories")
    rows = []
    for v, trials in groups.items():
        with _service(opa, store[PINS[v]["rego"]]) as evaluate:
            rows.append(_row(v, trials, store, evaluate))
    return dict(
        engine="opa-unix",
        histories=len(histories),
        repeats=_REPEATS,
        setup_repeats=cost._SETUP_REPEATS,
        rows=rows,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opa", type=Path, help="trusted OPA v1 executable")
    print(canonical(measure(parser.parse_args().opa)))
