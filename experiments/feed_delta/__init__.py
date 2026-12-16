"""Account for both directions of an offline run-feed exchange, including recovery."""

import gzip
from collections import Counter
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.observer import _scripts
from premisewire import WireError, canonical
from premisewire.github import capture_run, from_capture
from premisewire.observer import NeedFullFeed, RunObserver, build_feed, feed_delta, restore_feed
from premisewire.protocol import _hash, decode
from premisewire.tracked import TrackedTurnStore

_CASE = "parcel"
_METHODS = ("full", "ranked", "delta")


def _long_history():
    names = ["Build", "Test", "Package", "Smoke"]
    for attempt in range(1, 65):
        run = dict(
            databaseId=1001,
            workflowDatabaseId=103,
            attempt=attempt,
            headSha="a" * 40,
            url=f"https://github.com/example/release/actions/runs/1001/attempts/{attempt}",
            status="completed",
            conclusion="success",
            jobs=[
                dict(
                    databaseId=4 * attempt + i, name=name, status="completed", conclusion="success"
                )
                for i, name in enumerate(names)
            ],
        )
        yield capture_run(run, run["headSha"], names)


def _cases():
    scripts = {name: (samples, ranks) for name, samples, ranks in _scripts()}
    for name, (samples, ranks) in scripts.items():
        for order in sorted(set(permutations(ranks))):
            yield name + "-" + "".join(map(str, order)), "replay", samples, (1, *order)
    rerun = scripts["rerun"][0]
    for key in ("stale", "loss", "extension", "fork"):
        order = (1, 2, 3, 3) if key == "fork" else (1, 2, 3)
        yield key, key, rerun, order
    yield "long", "long", list(_long_history()), tuple(range(1, 65))


def _send(log, kind, value):
    raw = canonical(value).encode()
    packed = gzip.compress(raw, compresslevel=6, mtime=0)
    if gzip.decompress(packed) != raw:
        raise ValueError("gzip round trip failed")
    row = dict(kind=kind, bytes=len(raw), gzip=len(packed))
    if kind == "delta":
        row["offset"] = value["offset"]
    log.append(row)
    return raw


def _ranked(store, log, sample, position, prior):
    # Give the conventional reader a separately authorized position and snapshot.
    body = dict(format="example/ranked/1", case=_CASE, position=position, sample=sample)
    expected = _hash(body)
    data = decode(_send(log, "ranked", dict(body, digest=expected)))
    if data.pop("digest") != expected or _hash(data) != expected:
        raise ValueError("ranked packet changed")
    capture = data["sample"]
    if capture is not None:
        from_capture(capture)
    revision = data["position"]
    if revision < prior:
        return "delayed"
    store.publish(
        case_id=data["case"],
        revision=revision,
        fingerprint=None if capture is None else capture["fingerprint"],
    )
    return "duplicate" if revision == prior else "advanced"


class _Receiver:
    def __init__(self, path):
        self.store = TrackedTurnStore.create(path)
        self.reader = RunObserver(path)
        self.cache = None
        self.head = 0

    def receive(self, log, feed, since):
        key = dict(case_id=_CASE, expected=feed["digest"])
        if since is not None:
            wire = _send(log, "delta", feed_delta(feed, since=since))
            try:
                result = self.reader.apply_delta(wire, base=self.cache, **key)
            except NeedFullFeed:
                # Count the failed delivery, the request and the complete retry.
                request = decode(_send(log, "request", dict(case=_CASE, full=key["expected"])))
                if request["full"] != feed["digest"]:
                    raise ValueError("wrong recovery target") from None
            else:
                if result["outcome"] == "advanced":
                    self.cache = restore_feed(wire, base=self.cache, **key)
                return result["outcome"]
        wire = _send(log, "full", feed)
        result = self.reader.apply(wire, **key)
        if result["outcome"] == "advanced":
            self.cache = decode(wire)
        return result["outcome"]

    def deliver(self, method, feed, since, conflict):
        log = []
        position = len(feed["samples"])
        if method == "ranked":
            outcome = _ranked(self.store, log, feed["samples"][-1], position, self.head)
        else:
            try:
                outcome = self.receive(log, feed, since if method == "delta" else None)
            except WireError as exc:
                if not conflict or "conflicting run history" not in str(exc):
                    raise
                outcome = "conflict"
        reply = self.store.head(case_id=_CASE)
        self.head = reply["revision"]
        if outcome == "conflict":
            _send(log, "conflict", dict(case=_CASE, conflict=feed["digest"]))
            ack = None
        else:
            if method == "delta":
                reply = self.reader.head(case_id=_CASE)
                if self.cache["digest"] != reply["digest"]:
                    raise ValueError("receiver cache does not match the published head")
            ack = decode(_send(log, "ack", reply))
        return dict(target=position, head=self.head, outcome=outcome, messages=log), ack


def _run(path, method, group, feeds, snapshots, conflict):
    receiver = _Receiver(path)
    steps = []
    ack = opening = None
    for i, packet in enumerate(feeds):
        last = i == len(feeds) - 1
        if group == "loss" and last:
            receiver = _Receiver(path.with_suffix(".replacement"))
        # Shuffled packets were all prepared after the opening ACK. A repeat
        # of the bootstrap replays those original bytes, even after progress.
        since = opening if group in ("replay", "stale", "extension", "fork") else ack
        if len(packet["samples"]) == 1:
            since = None
        step, ack = receiver.deliver(method, packet, since, last and conflict)
        saved = receiver.store.head(case_id=_CASE)
        if saved["fingerprint"] != snapshots[saved["revision"]]:
            raise ValueError("publication does not match the held capture")
        if not i:
            opening = ack
        steps.append(step)
    return steps


def _schedule(root, name, group, samples, order):
    conflict = group in ("extension", "fork")
    packets = []
    expected = []
    prior = 0
    for index, rank in enumerate(order):
        prefix = samples[:rank]
        if name.startswith("repeat-") and rank >= 2:
            prefix.insert(2, samples[1])
        if conflict and index == len(order) - 1:
            prefix = [samples[0], None, samples[2]]
        else:
            prior = max(prior, rank)
        packets.append(build_feed(case_id=_CASE, samples=prefix))
        expected.append(prior)
    snapshots = {i: s and s["fingerprint"] for i, s in enumerate(samples, 1)}
    methods = {
        method: _run(root / f"{name}-{method}.db", method, group, packets, snapshots, conflict)
        for method in _METHODS
    }
    return dict(
        group=group, order=list(order), expected=expected, source=len(samples), methods=methods
    )


def _score(total, row, method):
    steps = row["methods"][method]
    total.update(
        schedules=1,
        deliveries=len(steps),
        missed_source=int(max(row["order"]) < row["source"]),
        missed_forks=int(
            row["group"] in ("extension", "fork") and steps[-1]["outcome"] != "conflict"
        ),
    )
    for expected, step in zip(row["expected"], steps, strict=True):
        total.update(
            incorrect_publications=step["head"] != expected,
            rejections=step["outcome"] == "conflict",
        )
        for index, message in enumerate(step["messages"]):
            direction = "payload" if index % 2 == 0 else "reply"
            total.update(
                packets=direction == "payload", extra_requests=message["kind"] == "request"
            )
            for metric in ("bytes", "gzip"):
                total[metric] += message[metric]
                total[f"{direction}_{metric}"] += message[metric]


def benchmark(*, details=False):
    """Replay each publication and charge every packet, acknowledgement and retry."""
    groups = {}
    rows = {}
    with TemporaryDirectory() as folder:
        for name, group, samples, order in _cases():
            row = _schedule(Path(folder), name, group, samples, order)
            scores = groups.setdefault(group, {method: Counter() for method in _METHODS})
            for method in _METHODS:
                _score(scores[method], row, method)
            if details:
                rows[name] = row
    return dict(groups=groups, details=rows) if details else dict(groups=groups)
