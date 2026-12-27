"""Compare three transports while replaying identical authenticated actions."""

import sqlite3
from base64 import b64encode
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

import premisewire as pw
from premisewire.protocol import decode

from ..correction_choices.study import Trial
from ..correction_expansion.study import access, compile_case, wire
from ..correction_queue import study as queue_study
from ..journal.schedules import reject, require
from . import timing

ROOT = Path(__file__).parent
METHODS = ("json", "routed", "pws1")
WIDTHS = (4, 16, 48)


def fingerprint():
    files = [
        ROOT / name
        for name in ("PLAN.md", "cases.json", "study.py", "peer.mjs", "timing.py", "timing.mjs")
    ]
    files += [
        Path(pw.__file__).parent / "correction_frame.py",
        ROOT.parents[1] / "integrations/node/correction-frame.mjs",
    ]
    hashes = {f.name: sha256(f.read_bytes()).hexdigest() for f in files}
    hashes["prior"] = queue_study.fingerprint()
    return sha256(wire(hashes)).hexdigest()


@dataclass(frozen=True)
class Message:
    name: str
    stage: str
    choice: str | None
    raw: bytes
    envelope: bytes
    frame: bytes

    def vector(self):
        return dict(
            conversation=self.name,
            stage=self.stage,
            envelope=self.envelope.decode(),
            frame=self.frame.hex(),
        )


@dataclass(frozen=True)
class Flow:
    case: Trial
    path: str
    menu: bytes
    retries: int
    messages: tuple[Message, ...]


def message(name, stage, choice, raw):
    envelope = queue_study.packet(raw, name, stage)
    frame = pw.pack_correction_submission(envelope, conversation=name, stage=stage)
    return Message(name, stage, choice, raw, envelope, frame)


def flows():
    cases = [compile_case(row) for row in decode((ROOT / "cases.json").read_bytes())]
    require(len(cases) == 24 and len({t.name for t in cases}) == 24, "expected 24 histories")
    for i, t in enumerate(cases):
        for j, path in enumerate(queue_study.STAGES):
            action = queue_study.action(t, path)
            reply = action.reply(action.selection)
            for k, width in enumerate(WIDTHS):
                name = f"c{3 * i + j:03d}".ljust(width, "x")
                steps = []
                if action.more is not None:
                    steps.append(message(name, "short", "all", action.more))
                steps.append(message(name, path, action.selection, reply))
                yield Flow(t, path, action.menu, (0, 1, 3)[(i + j + k) % 3], tuple(steps))


def compare(messages, vectors):
    result = run(
        ["node", ROOT / "peer.mjs"],
        input=wire(vectors),
        capture_output=True,
        timeout=60,
        check=True,
    )
    frames = {}
    for item, peer in zip(messages, decode(result.stdout), strict=True):
        require(
            peer == dict(frame=item.frame.hex(), envelope=item.envelope.decode()),
            "different peer bytes",
        )
        frame = bytes.fromhex(peer["frame"])
        route = dict(conversation=item.name, stage=item.stage)
        require(
            pw.unpack_correction_submission(frame, **route) == item.envelope, "different envelope"
        )
        for bad in (frame[:-1], frame + bytes([0])):
            reject(pw.unpack_correction_submission, bad, **route)
        frames[item.name, item.stage] = frame
    require(len(frames) == len(messages), "reused message route")
    return frames


def receive(method, item, frames, name, stage):
    route = dict(conversation=name, stage=stage)
    if method == "pws1":
        return pw.unpack_correction_submission(frames[item.name, item.stage], **route)
    if method == "json":
        pw.read_correction_submission(item.envelope, **route)
        return item.envelope
    require(method == "routed", "unknown transport")
    # A trusted channel supplies metadata separately. The bare bytes alone cannot do this.
    if (item.name, item.stage) != (name, stage):
        raise pw.WireError("different transport route")
    return wire(pw.correction_submission(item.raw, **route))


def costs(flow):
    menu = len(flow.menu)
    costs = Counter(
        conversations=1,
        menus=menu,
        actions=len(flow.messages),
        deliveries=len(flow.messages) * (1 + flow.retries),
    )
    for key in (*METHODS, "base64", "body"):
        costs[key] = costs["first_" + key] = menu
    for item in flow.messages:
        sizes = dict(
            json=len(item.envelope),
            routed=len(item.raw),
            pws1=len(item.frame),
            base64=len(b64encode(item.frame)),
            body=len(item.frame) - 6 - len(item.name),
        )
        for key, length in sizes.items():
            costs[key] += length * (1 + flow.retries)
            costs["first_" + key] += length
    return costs


def traffic(schedule):
    totals = Counter()
    widths, paths = {}, {}
    for flow in schedule:
        row = costs(flow)
        totals.update(row)
        widths.setdefault(str(len(flow.messages[0].name)), Counter()).update(row)
        paths.setdefault(flow.path, Counter()).update(row)
    return dict(totals=totals, by_width=widths, by_path=paths)


def stale(queue, t, data, item, checks):
    for journal, latest in (
        (t.before, lambda: None),
        (t.before, lambda: t.grant(t.before, 2)),
        (t.after, lambda: t.grant(t.after)),
    ):
        reject(
            queue.submit,
            data,
            journal,
            t.request,
            item.choice,
            conversation=item.name,
            stage=item.stage,
            writer=t.writer,
            latest=latest,
        )
        checks["stale"] += 1


def replay(path, schedule, method, frames):
    queue = pw.CorrectionQueue.create(path)
    empty = path.stat().st_size
    checks = Counter()
    expected = []
    for sequence, flow in enumerate(schedule, 1):
        t = flow.case
        first = flow.messages[0]
        queue.register(first.name, flow.menu, t.before, t.request, **t.options(first.stage))
        for item in flow.messages:
            name, stage = item.name, item.stage
            route = dict(conversation=name, stage=stage)
            wrong = "short" if stage != "short" else "all"
            reject(receive, method, item, frames, name, wrong)
            # The other route has a byte-identical inner reply from this same history.
            other = name[:4] if len(name) > 4 else name.ljust(16, "x")
            reject(receive, method, item, frames, other, stage)
            checks["wrong_stage"] += 1
            checks["wrong_destination"] += 1
            data = receive(method, item, frames, name, stage)
            require(data == item.envelope, "transport changed the original submission")
            stale(queue, t, data, item, checks)
            swap = None if item.choice is not None else decode(flow.menu)["choices"][0]
            reject(queue.submit, data, t.before, t.request, swap, **route, **access(t))
            checks["substitutions"] += 1
            more = item.choice == "all"
            outcome = "expanded" if more else "recorded"
            for attempt in range(1 + flow.retries):
                if attempt:
                    queue = pw.CorrectionQueue(path)
                    data = receive(method, item, frames, name, stage)
                    require(data == item.envelope, "changed retry")
                receipt = queue.submit(data, t.before, t.request, item.choice, **route, **access(t))
                status = "duplicate" if attempt else outcome
                require(
                    receipt == dict(**route, outcome=status, sequence=None if more else sequence),
                    "different acknowledgement",
                )
                checks[status] += 1
            stale(queue, t, data, item, checks)
            if not more:
                expected.append(dict(**route, selection=item.choice, sequence=sequence))
    actual = []
    while rows := queue.entries(after=len(actual), limit=50):
        require(
            rows == expected[len(actual) : len(actual) + len(rows)], "different stored decisions"
        )
        actual.extend(rows)
    require(actual == expected, "missing decisions")
    with closing(sqlite3.connect(path)) as db:
        stored = db.execute("""SELECT SUM(length(menu)),SUM(length(more)),SUM(length(display))
                            FROM conversations""").fetchone()
        page = db.execute("PRAGMA page_size").fetchone()[0]
    return (
        dict(
            per_transport=checks,
            retained_bytes=dict(zip(("menu", "more", "display"), stored, strict=True)),
        ),
        dict(empty=empty, populated=path.stat().st_size, page_size=page),
    )


def study(*, measure=False):
    stamp = fingerprint()
    schedule = list(flows())
    messages = [item for flow in schedule for item in flow.messages]
    vectors = [item.vector() for item in messages]
    frames = compare(messages, vectors)
    report = dict(study=stamp, **traffic(schedule))
    storage = {}
    with TemporaryDirectory() as folder:
        for method in METHODS:
            summary, storage[method] = replay(
                Path(folder) / f"{method}.sqlite", schedule, method, frames
            )
            if method == "json":
                report.update(summary)
            else:
                require(
                    all(report[key] == value for key, value in summary.items()),
                    "transport differences",
                )
    totals = report["totals"]
    report["meets_screen"] = 10 * totals["pws1"] <= 7 * totals["json"]
    if measure:
        report["local"] = dict(
            timing=timing.measure(vectors), storage=storage, sqlite=sqlite3.sqlite_version
        )
    require(fingerprint() == stamp, "inputs changed during comparison")
    return report
