"""Compare a separate worker, direct access and one approved cached row."""

import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from threading import Event

from premisewire import WireError, answer_build_read, canonical, serve_build_worker
from premisewire.protocol import decode

from ..build_explanation.cases import stamp
from ..journal.schedules import require
from .cases import CONTROLS, POSITIONS, file_hashes, local, prepare, raw, score


class Worker:
    """Consume a fixed schedule once for issuance and once for verification."""

    def __init__(self, root, inputs, trials):
        self.root = root
        self.inputs = inputs
        self.trials = iter([t for t in trials if t.contacts] * 2)
        self.costs = []
        self.nonces = set()
        self.saved = None

    def __call__(self, request):
        trial = next(self.trials)
        query = decode(request)
        nonce = query["nonce"]
        require(re.fullmatch("[a-f0-9]{64}", nonce) and nonce not in self.nonces, "reused nonce")
        self.nonces.add(nonce)
        expected = dict(
            format="premisewire/build-read/1", authority=stamp(trial.opening), nonce=nonce
        )
        require(request == raw(expected), "worker received the wrong request")
        costs = Counter(request_bytes=len(request))
        self.costs.append(costs)
        reply = self._read(trial, request, costs)
        if trial.name == "current":
            self.saved = reply
        elif trial.name == "disconnect":
            require(reply, "expected a reply to discard")
            reply = b""
        elif trial.name == "replay":
            require(self.saved and reply != self.saved, "expected a different request")
            reply = self.saved
        costs["reply_bytes"] = len(reply)
        costs["position_pairs"] = int(bool(reply))
        capture = self.inputs["left"][0]
        private = [
            capture["repository"],
            capture["sha"],
            *capture["jobs"],
            trial.opening["grant"]["archive"],
            str(self.root),
            "active.sqlite",
        ]
        costs["private_values"] = sum(
            s.encode() in data for s in private for data in (request, reply)
        )
        require(not costs["private_values"], "raw fixture identity on the channel")
        if trial.name == "disconnect":
            raise OSError("simulated loss before sending reply")
        if not reply:
            raise WireError("no positions")
        return reply

    def _read(self, trial, request, costs):
        start = trial.opening
        if trial.name == "different-generation":
            start = dict(start, generation=start["generation"] + 1)
        end = trial.closing if trial.name == "withdraw-during" else start

        def authority():
            costs["worker_reads"] += 1
            return start if costs["worker_reads"] == 1 else end

        path = self.root / trial.scenario / "active.sqlite"
        try:
            reply = answer_build_read(
                request,
                path,
                raw(self.inputs["explanation"]),
                self.inputs["left"],
                self.inputs["right"],
                expected=self.inputs["expected"],
                authority=authority,
            )
        except WireError:
            reply = b""
        # An authorized attempt always receives a closing callback, even
        # when opening the journal failed. A mismatched request gets one read.
        attempts = costs["worker_reads"] - 1
        require(attempts == int(trial.name != "different-generation"), "worker authority schedule")
        costs["journal_attempts"] = attempts
        if trial.name in ("different-generation", "missing", "swapped", "withdraw-during"):
            require(not reply, "worker supplied unsupported positions")
        else:
            expected = dict(
                format="premisewire/build-read-result/1",
                request=sha256(request).hexdigest(),
                first=POSITIONS[trial.scenario],
            )
            require(reply == raw(expected), "wrong worker projection")
        return reply


def _channel(root, inputs, trials):
    worker = Worker(root, inputs, trials)
    contacts = sum(t.contacts for t in trials)
    with TemporaryDirectory(dir="/tmp") as directory, ThreadPoolExecutor(1) as pool:
        path = Path(directory) / "read.sock"
        ready = Event()
        service = pool.submit(
            serve_build_worker, path, worker, requests=2 * contacts, timeout=5, ready=ready.set
        )
        require(ready.wait(5), "worker did not start")
        schedule = [dict(opening=t.opening, closing=t.closing) for t in trials]
        payload = raw(dict(channel=str(path), inputs=inputs, trials=schedule))
        require(str(root).encode() not in payload and b".sqlite" not in payload, "journal path")
        peer = run(
            ["node", Path(__file__).with_name("peer.mjs")],
            input=payload,
            capture_output=True,
            timeout=45,
        )
        service.result()
        require(peer.returncode == 0, peer.stderr[:1200].decode(errors="replace"))
        require(not path.exists(), "worker left socket behind")
    issued = worker.costs[:contacts]
    require(len(issued) == contacts and issued == worker.costs[contacts:], "worker replay costs")
    attempts = iter(issued)
    for trial, item in zip(trials, decode(peer.stdout), strict=True):
        costs = item["costs"]
        if trial.contacts:
            server = next(attempts)
            for key in ("request_bytes", "reply_bytes"):
                require(server[key] == costs[key], "reader and worker byte counts differ")
            costs.update(server)
        yield trial, item["packet"], costs


def study():
    digest = sha256()
    direct, cache, worker, controls = (
        Counter(correct=0, withheld=0, missed=0, unsupported=0) for _ in range(4)
    )
    with TemporaryDirectory() as directory:
        root = Path(directory)
        inputs, trials, original = prepare(root)
        initial = file_hashes(root)
        cached = trials[0].opening["permission"], original
        for t, packet, costs in _channel(root, inputs, trials):
            expected = t.packet(inputs)
            require(raw(packet) == raw(expected), t.name)
            digest.update(raw(packet) + b"\n")
            if t.name in CONTROLS:
                controls.update(costs)
                score(controls, packet, expected)
                continue
            worker.update(costs)
            score(worker, packet, expected)
            answer = local(root, inputs, t, direct)
            require(raw(answer) == raw(packet), "direct and worker disagree")
            score(direct, answer, expected)
            previous = local(root, inputs, t, cache, cached=cached)
            if t.status == "replaced":
                expected_cache = dict(expected, status="unavailable", current=None)
            elif t.name in ("missing", "swapped"):
                expected_cache = dict(expected, status="current", current=inputs["previous"])
            else:
                expected_cache = expected
            require(raw(previous) == raw(expected_cache), "cache outcome")
            score(cache, previous, expected)
        require(initial == file_hashes(root), "fixture changed")
    return dict(
        trials=len(trials) - len(CONTROLS),
        verified=len(trials),
        packet_digest=digest.hexdigest(),
        direct=direct,
        cache=cache,
        worker=worker,
        controls=controls,
    )


if __name__ == "__main__":
    print(canonical(study()))
