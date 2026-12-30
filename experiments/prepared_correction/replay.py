"""Use independent observers and receiving stores for the same publication."""

import sqlite3
from contextlib import ExitStack, closing, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import premisewire as pw
from premisewire.correction_answer import _counts

from ..journal.schedules import reject, require
from ..replica_observer.replay import Host, _prepare


def _time(fn, *args, **kwargs):
    start = perf_counter_ns()
    result = fn(*args, **kwargs)
    return result, perf_counter_ns() - start


class Reader(Host):
    def __init__(self, root, grants, stack, source, original, prior, method):
        name = root / method
        db = grants.enter_context(
            closing(sqlite3.connect(name.with_suffix(".db"), isolation_level=None))
        )
        super().__init__("observer", source, db, original)
        self.store = pw.JournalStore(name.with_suffix(".reader"), source.policy, "desk")
        self.store.apply(prior.update(), target=prior.pin)
        self.authorize(prior.pin)
        self.prepared = method == "prepared"
        self.reader = stack.enter_context(self.open())
        self.session, self.setup = None, 0
        if self.prepared:
            self.session, self.setup = _time(lambda: stack.enter_context(self.prepare()))

    def prepare(self):
        return pw.prepare_correction(**self.original) if self.prepared else nullcontext()

    def recover(self):
        if self.prepared:
            return self.session.refresh(self.store, latest=self.latest, fetch=self.fetch)
        return super().recover(self.store)

    def show(self, journal):
        if self.prepared:
            return self.session.render(journal, latest=self.latest)
        return super().show(journal)

    def verify(self, answer, journal):
        if self.prepared:
            packet = pw.canonical(answer).encode()
            return self.session.verify(packet, journal, latest=self.latest)
        return super().verify(answer, journal)

    def reopen(self):
        with self.open() as self.reader, self.prepare() as self.session:
            current = pw.JournalStore(self.store.path, self.source.policy, "desk").read()
            return self.show(current)

    def follow(self, prior, final):
        self.authorize(final.pin)
        answer, recovery = _time(self.recover)
        require(self.checks == 3 and self.frames == [final.update(prior.pin)], "wrong recovery")
        current = self.store.read()
        require(current.pin == final.pin, "wrong publication")
        require(
            (answer["at_edit"], answer["status"], answer["support"], answer["opposition"])
            == ("supported", "conflict", 2, 1),
            "wrong answer",
        )
        renders = [_time(self.show, current) for _ in range(5)]
        text = renders[0][0]
        require(self.checks == 13 and all(s == text for s, _ in renders), "wrong display")
        require(self.verify(answer, current) == answer, "wrong receipt")
        self.authorize(prior.pin)
        reject(self.show, prior)
        self.authorize(final.pin, None)
        reject(self.show, current)
        self.authorize(final.pin, 8)
        reject(self.verify, answer, current)
        require(self.recover() == dict(answer, generation=8), "wrong renewed answer")
        require(self.checks == 21 and len(self.frames) == 1, "wrong access or fetch count")
        costs = dict(setup=self.setup, recovery=recovery, display=[ns for _, ns in renders])
        return (pw.canonical(answer), text), costs


def _diagnose(host, current):
    _, edit = _time(pw.verify_correction_change, **host.original)
    grants, access = _time(lambda: (host.latest(), host.latest()))
    counts, counting = _time(_counts, current, "east.pass")
    require(grants[0] == grants[1] and grants[0]["pin"] == current.pin, "wrong grant")
    require(counts == (2, 1), "wrong diagnostic counts")
    return dict(edit=edit, grants=access, counts=counting)


def trial(size, late, mode, prepared_first):
    methods = ("prepared", "fresh") if prepared_first else ("fresh", "prepared")
    with TemporaryDirectory() as folder, ExitStack() as grants:
        root = Path(folder)
        source, original = _prepare(root, size, late, mode)
        source.record("audit", "assert", "east.pass", "Audit also passed the export.")
        prior = source.journal("desk")
        with ExitStack() as stack:
            readers = {}
            for name in methods:
                # Keep each host permission database open across reader restarts.
                reader = Reader(root, grants, stack, source, original, prior, name)
                readers[name] = reader
            source.record("audit", "assert", "!east.pass", "Audit found a missing tile.")
            final = source.journal("desk")
            require(len(final.events) == size, "wrong event count")
            results, timings = {}, {}
            for name, host in readers.items():
                results[name], timings[name] = host.follow(prior, final)
            require(results["prepared"] == results["fresh"], "reader disagreement")
        for name, host in readers.items():
            text, elapsed = _time(host.reopen)
            require(text == results[name][1] and host.checks == 23, "restart mismatch")
            timings[name]["reopen"] = elapsed
        host = readers["fresh"]
        with host.open() as host.reader:
            diagnostics = _diagnose(host, final)
        return dict(checks=23, frame=len(host.frames[0]), diagnostic=diagnostics, **timings)
