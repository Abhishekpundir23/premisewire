"""Read one current receiving store under four display policies."""

from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

import premisewire as pw

from ..correction_group.fixture import Host, history
from ..correction_group.replay import _vector
from ..journal.schedules import reject, require

METHODS = ("whole", "four", "independent", "individual")


def masks(n):
    return (
        (),
        tuple(range(n)),
        (0,),
        tuple(range(4)),
        tuple(range(0, n, 4)),
        tuple(range(0, n, 2)),
    )


def visible(n, denied, method):
    # Score by row index, independently of the host's digest lookup.
    if method == "whole" and denied:
        return []
    if method == "four":
        blocked = {i // 4 for i in denied}
        return [i for i in range(n) if i // 4 not in blocked]
    return [i for i in range(n) if i not in denied]


def layout(keys, method):
    width = {"whole": len(keys), "four": 4, "independent": 1, "individual": 1}[method]
    return tuple(keys[i : i + width] for i in range(0, len(keys), width))


class Display:
    def __init__(self, host, method):
        self.host = host
        self.method = method
        self.keys = tuple(g["correction"] for g in host.grants)
        self.sections = layout(self.keys, method)
        self.readers = dict(zip(self.keys, host.readers, strict=True))
        self.lookups = []
        self.samples = 0
        self.first = None

    def latest(self):
        self.samples += 1
        rows = self.host.db.execute("SELECT id,generation FROM access ORDER BY id")
        active = {
            self.keys[i]: dict(self.host.grants[i], generation=g) for i, g in rows if g is not None
        }
        grants = []
        for section in self.sections:
            if all(key in active for key in section):
                grants.extend(active[key] for key in section)
        state = None
        if grants:
            state = dict(
                scope="correction-group",
                receiver="desk",
                pin=self.host.observer.pin(),
                grants=grants,
            )
        if self.samples == 1:
            self.first = state
        return state

    def resolve(self, key):
        self.lookups.append(key)
        return self.readers[key]

    def individual(self):
        # Hold the host's decision stable while assembling the display. Share
        # the journal and the opening grant rather than reopening either per row.
        state = self.latest()
        if state is None:
            raise pw.WireError("Empty display")
        current = self.host.store.read()
        answers = []
        for g in state["grants"]:
            reader = self.resolve(g["correction"])
            single = dict(
                scope="correction-answer",
                receiver="desk",
                pin=state["pin"],
                goal=g["goal"],
                after=g["after"],
                generation=g["generation"],
            )
            row = reader.answer(current, latest=single.copy)
            require(row["correction"] == g["correction"], "approval mismatch")
            answers.append(row)
        return dict(
            format="premisewire/correction-group/1",
            receiver="desk",
            pin=current.pin,
            answers=answers,
        )

    def release(self):
        if self.method == "individual":
            result = self.individual()
        else:
            result = pw.refresh_correction_panel(
                self.sections,
                self.host.store,
                latest=self.latest,
                resolve=self.resolve,
                fetch=self.host.fetch,
            )
        packet = pw.canonical(result).encode()
        if self.latest() != self.first:
            raise pw.WireError("Host decision changed")
        return packet


def measure(view):
    loads = 0
    original = pw.JournalStore._read

    def count(store, db):
        nonlocal loads
        loads += 1
        return original(store, db)

    with patch.object(pw.JournalStore, "_read", count):
        start = perf_counter_ns()
        try:
            packet = view.release()
        except pw.WireError:
            require(view.first is None, "unexpected refusal")
            packet = b""
        elapsed = perf_counter_ns() - start
    require(not view.host.frames, "unexpected fetch")
    require(loads == int(bool(packet)), "unexpected journal reads")
    expected = 2 if view.method == "individual" else 4
    require(view.samples == (expected if packet else 1), "wrong query count")
    return packet, dict(
        ns=elapsed, loads=loads, queries=view.samples, bytes=len(packet), shown=len(view.lookups)
    )


def oracle(host, final, denied):
    return {
        i: pw.correction_answer(**edit, current=final, latest=host.single(i))
        for i, edit in enumerate(host.edits)
        if i not in denied
    }


def score(view, packet, denied, answers, final):
    wanted = visible(len(view.keys), denied, view.method)
    require(view.lookups == [view.keys[i] for i in wanted], "resolved different approvals")
    expected = b""
    if wanted:
        expected = pw.canonical(
            dict(
                format="premisewire/correction-group/1",
                receiver="desk",
                pin=final.pin,
                answers=[answers[i] for i in wanted],
            )
        ).encode()
    require(packet == expected, "unexpected bytes")
    for i, g in enumerate(view.host.grants):
        if i not in wanted:
            for field in ("goal", "after", "correction"):
                require(pw.canonical(g[field]).encode() not in packet, "withheld field in packet")


def _challenge(keys, readers, opening, final, state, point, change):
    sections = layout(keys, "four")
    original = pw.canonical(state)
    samples = 0

    def alter():
        if change == "publish":
            state["pin"] = final.pin
        elif change == "renew":
            state["grants"][0]["generation"] += 1
        else:
            del state["grants"][:4]

    def latest():
        nonlocal samples
        samples += 1
        if point == "final" and samples == 3:
            alter()
        return state

    def resolve(key):
        if point == "resolve" and key == keys[-1]:
            alter()
        return readers[key]

    def display():
        panel = pw.correction_panel(sections, opening, latest=latest, resolve=resolve)
        packet = pw.canonical(panel).encode()
        if point == "release":
            alter()
        if pw.canonical(latest()) != original:
            raise pw.WireError("Changed before release")
        return packet

    reject(display)
    require(samples == {"resolve": 2, "final": 3, "release": 4}[point], "wrong refusal point")
    require(pw.canonical(state) != original, "no interruption")


def interrupt(host, opening, final):
    # Advance from the opening to the recorded Audit publication. This also
    # tests the last legal update at the 2,048 event limit.
    keys = tuple(g["correction"] for g in host.grants)
    readers = dict(zip(keys, host.readers, strict=True))
    refused = 0
    for point in ("resolve", "final", "release"):
        for change in ("withdraw", "renew", "publish"):
            state = dict(
                scope="correction-group",
                receiver="desk",
                pin=opening.pin,
                grants=[g.copy() for g in host.grants],
            )
            _challenge(keys, readers, opening, final, state, point, change)
            refused += 1
    return refused


def trial(n, size, mode, order, *, peer=False):
    with TemporaryDirectory() as folder, ExitStack() as stack:
        root = Path(folder)
        source, edits, opening = history(root, n, size, mode)
        host = Host(root, "view", stack, source, edits, opening)
        source.record("audit", "assert", f"!export{n - 1}.pass", "Audit found an error.")
        final = source.journal("desk")
        host.store.apply(final.update(opening.pin), target=final.pin)
        host.open(stack, final.pin)
        vector = None
        if peer:
            inputs = _vector(host, final, None)
            vector = {k: inputs[k] for k in ("policy", "history", "pin", "approvals")}
            vector["cases"] = []
        records = []
        for mask, denied in enumerate(masks(n)):
            generation = mask + 1
            host.db.executemany(
                "UPDATE access SET generation=? WHERE id=?",
                [(None if i in denied else generation, i) for i in range(n)],
            )
            answers = oracle(host, final, denied)
            costs = {}
            for method in order:
                view = Display(host, method)
                packet, costs[method] = measure(view)
                score(view, packet, denied, answers, final)
                if peer and method != "individual":
                    vector["cases"].append(dict(method=method, mask=mask, packet=packet.decode()))
            records.append(dict(mask=mask, allowed=len(answers), costs=costs))
        if peer:
            vector["refused"] = interrupt(host, opening, final)
        return records, vector
