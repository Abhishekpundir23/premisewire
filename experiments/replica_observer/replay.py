"""Use one source, a separate grant database and a persistent receiving journal."""

import sqlite3
from contextlib import closing, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import premisewire as pw
from examples.correction_answer_demo import approve, encode

from ..journal.schedules import reject, require

MODES = ("full", "observer", "announcement")


def _io():
    with open("/proc/self/io", "rb", buffering=0) as stream:
        raw = stream.read(4096)
    return int(dict(line.split(b": ") for line in raw.splitlines())[b"rchar"]), len(raw)


def timed(costs, name, operation):
    if costs is None:
        return operation()
    count, overhead = _io()
    start = perf_counter_ns()
    result = operation()
    elapsed = perf_counter_ns() - start
    read = _io()[0] - count - overhead
    require(elapsed > 0 and read >= 0, "invalid measurement")
    costs[name] = dict(ns=elapsed, read=read)
    return result


def _prepare(root, size, late, mode):
    lines = [
        "wire 1 exports",
        "source qa east.pass",
        "source audit east.pass",
        "source feed west.pass",
    ]
    for i in range(1, size - 4):
        lines.append(
            f'feed:{i} + west.pass "West export passed."'
            if i % 2
            else f'feed:{i} - feed:{i - 1} "That was a preview."'
        )
    policy, events = pw.parse("\n".join(lines) + "\n")
    source = pw.Replica(root / "source.db", policy)
    require(mode in ("wal", "delete"), "unknown journaling mode")
    with closing(sqlite3.connect(source.path)) as db:
        require(db.execute("PRAGMA journal_mode=" + mode).fetchone() == (mode,), "mode unavailable")

    def unrelated():
        n = source.receive(pw.packet(policy, events), writers=["feed"])
        require(n == size - 5, "incomplete unrelated reports")

    if late:
        unrelated()
    source.record("qa", "assert", "!east.pass", "The preview failed.")
    before = source.journal("desk")
    queue = pw.CorrectionQueue.create(root / "queue.db")
    data, edit = approve(source, queue, before)
    after = source.journal("desk")
    if not late:
        unrelated()
    original = dict(
        data=data,
        before=before,
        after=after,
        edit=edit,
        review_id=pw.correction_queue_id(queue),
        generation=1,
    )
    return source, original


class Host:
    def __init__(self, method, source, grant, original):
        self.method = method
        self.source = source
        self.db = grant
        self.original = original
        self.db.execute("CREATE TABLE access(pin TEXT, generation INTEGER)")
        self.db.execute("INSERT INTO access VALUES(NULL, NULL)")
        self.checks = 0
        self.frames = []

    def authorize(self, pin, generation=7):
        self.db.execute("UPDATE access SET pin=?,generation=?", (pin, generation))

    def open(self):
        if self.method == "observer":
            (pin,) = self.db.execute("SELECT pin FROM access").fetchone()
            return pw.observe_replica(self.source, "desk", opening=pin)
        return nullcontext()

    def latest(self):
        self.checks += 1
        pin, generation = self.db.execute("SELECT pin,generation FROM access").fetchone()
        if generation is None:
            return None
        if self.method == "observer" and pin != self.reader.pin():
            return None
        if self.method == "full" and pin != self.source.journal("desk").pin:
            return None
        return dict(
            scope="correction-answer",
            receiver="desk",
            goal="east.pass",
            after=self.original["after"].pin,
            pin=pin,
            generation=generation,
        )

    def fetch(self, saved, target):
        if self.method == "observer":
            frame = self.reader.fetch(saved, target)
        else:
            current = self.source.journal("desk")
            require(current.pin == target, "source advanced")
            frame = current.update(saved)
        self.frames.append(frame)
        return frame

    def show(self, journal):
        return pw.render_correction_answer(**self.original, current=journal, latest=self.latest)

    def verify(self, answer, journal):
        return pw.verify_correction_answer(
            encode(answer), **self.original, current=journal, latest=self.latest
        )

    def recover(self, store):
        return pw.refresh_correction_answer(
            **self.original, store=store, latest=self.latest, fetch=self.fetch
        )


def _follow(host, path, size, costs):
    source = host.source
    store = pw.JournalStore(path, source.policy, "desk")
    prior = source.journal("desk")
    local = store.apply(prior.update(), target=prior.pin)
    host.authorize(prior.pin)
    publisher = pw.Replica(source.path, source.policy)
    with host.open() as host.reader:
        supported = host.recover(store)
        require(not host.frames and supported["status"] == "supported", "wrong opening")
        publisher.record("audit", "assert", "east.pass", "Audit also passed the export.")
        same = publisher.journal("desk")
        host.authorize(same.pin)
        repeated = host.recover(store)
        local = store.read()
        require(repeated["support"] == 2 and repeated["status"] == "supported", "lost agreement")
        reject(host.verify, supported, local)
        require(host.verify(repeated, local) == repeated, "wrong agreement receipt")
        require(host.frames == [same.update(prior.pin)], "wrong first update")
        publisher.record("audit", "assert", "!east.pass", "Audit found a missing tile.")
        final = publisher.journal("desk")
        host.authorize(final.pin)
        checks = host.checks
        answer = timed(costs, "recovery", lambda: host.recover(store))
        require(host.checks == checks + 3, "missing recovery checks")
        require(len(host.frames) == 2 and host.frames[1] == final.update(same.pin), "wrong suffix")
        local = store.read()
        require(local.pin == final.pin and len(local.events) == size, "wrong local history")
        require(
            answer["status"] == "conflict"
            and answer["opposition"] == 1
            and answer["support"] == 2
            and answer["at_edit"] == "supported",
            "wrong verdict",
        )
        checks = host.checks
        text = timed(costs, "display", lambda: host.show(local))
        require(host.checks == checks + 2 and "conflict" in text, "wrong display")
        require(host.verify(answer, local) == answer, "invalid final receipt")
        reject(host.verify, repeated, local)
        host.authorize(final.pin, None)
        reject(host.show, local)
        host.authorize(final.pin, 8)
        reject(host.verify, answer, local)
        renewed = host.recover(store)
        require(renewed == dict(answer, generation=8), "bad renewal")
        require(len(host.frames) == 2, "repeated retrieval")

    def reopen():
        with host.open() as host.reader:
            return host.show(pw.JournalStore(path, source.policy, "desk").read())

    checks = host.checks
    require(timed(costs, "reopen", reopen) == text and host.checks == checks + 2, "restart failed")
    return dict(frames=[len(f) for f in host.frames], checks=host.checks, status=answer["status"])


def _lag(host):
    source = host.source
    prior = source.journal("desk")
    host.authorize(prior.pin)
    with host.open() as host.reader:
        source.record("audit", "assert", "!east.pass", "Announcement pending.")
        try:
            text = host.show(prior)
        except pw.WireError:
            return False
        require("supported" in text, "unexpected prior display")
        return True


def trial(method, *, size=8, late=False, mode="delete", measure=False, lag=False):
    require(method in MODES and 8 <= size <= 2048, "invalid trial")
    with TemporaryDirectory() as folder:
        root = Path(folder)
        source, original = _prepare(root, size, late, mode)
        with closing(sqlite3.connect(root / "host.db", isolation_level=None)) as grant:
            host = Host(method, source, grant, original)
            if lag:
                return _lag(host)
            costs = {} if measure else None
            result = _follow(host, root / "reader.db", size, costs)
            if measure:
                result["costs"] = costs
            return result
