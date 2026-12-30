"""Single-owner synthetic publication and SQLite display grants."""

import sqlite3
from contextlib import closing

import premisewire as pw
from examples.correction_group_demo import approve, grant

from ..journal.schedules import require


def history(root, count, size, mode):
    goals = tuple(f"export{i}.pass" for i in range(count))
    lines = [
        "wire 1 exports",
        "source qa " + " ".join(goals),
        "source audit " + " ".join(goals),
        "source feed west.pass",
    ]
    for i in range(1, size - count * 3):
        lines.append(
            f'feed:{i} + west.pass "West export passed."'
            if i % 2
            else f'feed:{i} - feed:{i - 1} "Rechecking."'
        )
    policy, events = pw.parse("\n".join(lines) + "\n")
    source = pw.Replica(root / "source.db", policy)
    require(mode in ("wal", "delete"), "unknown SQLite mode")
    with closing(sqlite3.connect(source.path)) as db:
        require(db.execute("PRAGMA journal_mode=" + mode).fetchone() == (mode,), "wrong mode")
    queue = pw.CorrectionQueue.create(root / "queue.db")
    edits = [approve(source, queue, goal, i) for i, goal in enumerate(goals)]
    source.receive(pw.packet(policy, events), writers=["feed"])
    opening = source.journal("desk")
    require(len(opening.events) == size - 1, "wrong event count")
    return source, edits, opening


class Host:
    """This host serializes authority changes and publication with all reads."""

    def __init__(self, root, name, stack, source, edits, opening):
        self.source = source
        self.edits = edits
        self.path = root / (name + ".db")
        self.db = stack.enter_context(
            closing(sqlite3.connect(root / (name + "-access.db"), isolation_level=None))
        )
        self.db.execute("CREATE TABLE access(id INTEGER PRIMARY KEY, generation INTEGER)")
        self.db.executemany("INSERT INTO access VALUES(?,1)", [(i,) for i in range(len(edits))])
        self.grants = [grant(edit) for edit in edits]
        self.store = pw.JournalStore(self.path, source.policy, "desk")
        self.store.apply(opening.update(), target=opening.pin)
        self.frames = []

    def open(self, stack, pin):
        self.observer = stack.enter_context(pw.observe_replica(self.source, "desk", opening=pin))
        self.readers = tuple(stack.enter_context(pw.prepare_correction(**e)) for e in self.edits)
        self.store = pw.JournalStore(self.path, self.source.policy, "desk")

    def change(self, generation):
        self.db.execute("UPDATE access SET generation=? WHERE id=0", (generation,))

    def latest(self):
        rows = self.db.execute("SELECT id,generation FROM access ORDER BY id").fetchall()
        if any(g is None for _, g in rows):
            return None
        return dict(
            scope="correction-group",
            pin=self.observer.pin(),
            receiver="desk",
            grants=[dict(self.grants[i], generation=g) for i, g in rows],
        )

    def single(self, i):
        def latest():
            (generation,) = self.db.execute(
                "SELECT generation FROM access WHERE id=?", (i,)
            ).fetchone()
            if generation is None:
                return None
            return dict(
                scope="correction-answer",
                receiver="desk",
                pin=self.observer.pin(),
                after=self.grants[i]["after"],
                goal=self.grants[i]["goal"],
                generation=generation,
            )

        return latest

    def fetch(self, base, target):
        frame = self.observer.fetch(base, target)
        self.frames.append(frame)
        return frame

    def individual(self):
        state = self.latest()
        if state is None:
            raise pw.WireError("Display unavailable")
        rows = []
        for i, reader in enumerate(self.readers):
            row = reader.refresh(self.store, latest=self.single(i), fetch=self.fetch)
            if row["pin"] != state["pin"] or any(
                row[k] != value for k, value in state["grants"][i].items()
            ):
                raise pw.WireError("Display changed")
            rows.append(row)
        if self.latest() != state:
            raise pw.WireError("Display changed")
        return dict(
            format="premisewire/correction-group/1", receiver="desk", pin=state["pin"], answers=rows
        )

    def group(self):
        return pw.refresh_correction_group(
            self.readers, self.store, latest=self.latest, fetch=self.fetch
        )
