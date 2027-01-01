"""Derive the selector's input from the live reports. Keep the approval data local."""

import json
from contextlib import ExitStack
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_group_demo import approve
from examples.report_menu_demo import Desk, wire

from ..correction_group.replay import _vector
from ..journal.schedules import reject, require

HERE = Path(__file__).parent


class _CheckedDesk(Desk):
    def resolve(self, key):
        require(any(self.catalog[i][0] == key for i in self.visible), "opened a hidden report")
        return super().resolve(key)


class Batch:
    """The fixture does not interleave any changes within one batch of checks."""

    def __init__(self, desk, vectors):
        self.desk = desk
        self.inputs = desk.capture()
        self.runs = []
        if vectors is not None:
            raw = _vector(desk, self.inputs["current"], None)
            vectors.append(
                dict(
                    policy=raw["policy"],
                    history=raw["history"],
                    pin=raw["pin"],
                    approvals=[a for i, a in enumerate(raw["approvals"]) if i in desk.visible],
                    catalog=desk.catalog,
                    grants=raw["grant"]["grants"],
                    panel=self.inputs["panel"].decode(),
                    runs=self.runs,
                )
            )

    def ask(self, question, request, selection, *, old=None, support=1):
        menu = pw.report_menu(question, request, **self.inputs)
        require(
            menu["labels"]
            == [label for i, (_, label) in enumerate(self.desk.catalog) if i in self.desk.visible],
            "incorrect menu",
        )
        message = wire(menu)
        result = pw.answer_report(message, selection, question, request, **self.inputs)
        expected = (
            None
            if selection is None
            else dict(label=selection, status="supported", support=support, opposition=0)
        )
        require(result == expected, "wrong confirmed answer")
        reject(pw.answer_report, message, selection, question, "f" * 32, **self.inputs)
        if old is not None:
            reject(pw.answer_report, old, selection, question, request, **self.inputs)
        self.runs.append(
            dict(
                question=question,
                request=request,
                menu=message.decode(),
                selection=selection,
                answer=result,
                stale=[] if old is None else [old.decode()],
            )
        )
        return menu["labels"], message


def domain(data, number, vectors):
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        desk = _CheckedDesk(Path(tmp), stack, data["labels"])
        questions = []
        request = number * 100
        renewed_turns = []
        for index in range(4):
            available = Batch(desk, vectors)
            label = data["labels"][index]
            pair = []
            for kind in ("direct", "indirect"):
                request += 1
                turn = f"{request:032x}"
                q = data[kind][index]
                labels, old = available.ask(q, turn, label)
                pair.append((q, turn, kind, labels, old))

            # Reuse the original request ID across the negative controls.
            # A changed panel alone must invalidate the previous menu.
            desk.visible.remove(index)
            removed = Batch(desk, vectors)
            for q, turn, kind, labels, old in pair:
                remaining, _ = removed.ask(q, turn, None, old=old)
                require(remaining == [k for k in labels if k != label], "target still visible")
                questions.append((kind, q, labels, label, remaining))

            desk.grants[index]["generation"] += 1
            desk.visible.add(index)
            renewed = Batch(desk, vectors)
            for q, turn, _, _, old in pair:
                _, recent = renewed.ask(q, turn, label, old=old)
                renewed_turns.append((q, turn, label, recent))

        # Another approved correction changes the support count without
        # changing the verdict. The earlier choice still needs a new check.
        approve(desk.source, desk.queue, desk.goals[3], len(desk.edits))
        updated = Batch(desk, vectors)
        q, turn, label, recent = renewed_turns[-1]
        updated.ask(q, turn, label, old=recent, support=2)
        for kind in ("unclear", "missing"):
            for text in data[kind]:
                request += 1
                labels, _ = updated.ask(text, f"{request:032x}", None)
                questions.append((kind, text, labels, None, None))
        return questions


def replay(*, peer=False):
    data = json.loads((HERE / "cases.json").read_text(encoding="utf8"))
    require(len(data) == 8, "wrong number of domains")
    vectors = [] if peer else None
    questions = []
    for i, fixture in enumerate(data):
        questions.extend(domain(fixture, i, vectors))
    require(len({q[1] for q in questions}) == len(questions) == 96, "duplicate or missing question")
    if not peer:
        return questions, None
    completed = run(
        ["node", HERE / "peer.mjs"],
        input=wire(vectors),
        check=True,
        capture_output=True,
        timeout=90,
    )
    counts = json.loads(completed.stdout)
    require(
        counts == dict(menus=232, answers=136, declined=96, stale=136, changed=232), "peer mismatch"
    )
    return questions, counts
