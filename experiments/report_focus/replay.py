"""Build real desk offers and replay every handoff with independent readers."""

import json
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_group_demo import approve
from examples.report_menu_demo import wire

from ..journal.schedules import reject, require
from ..report_questions.replay import Batch, _CheckedDesk

HERE = Path(__file__).parent


@dataclass(frozen=True)
class Screen:
    rows: tuple[str, ...]
    prefix: str = ""
    suffix: str = ""
    more: bool = False

    def fill(self, row):
        return " ".join(filter(None, (self.prefix, row, self.suffix)))

    @property
    def labels(self):
        return tuple(self.fill(row) for row in self.rows)

    @property
    def heading(self):
        return self.fill("…") if self.prefix or self.suffix else ""

    @property
    def words(self):
        return 6 + sum(len(s.split()) for s in (*self.rows, self.heading)) + 3 * self.more

    @property
    def lines(self):
        return 2 + len(self.rows) + self.more + bool(self.heading)


@dataclass(frozen=True)
class Case:
    question: str
    kind: str
    target: str | None
    full: Screen
    focus: Screen


def exercise(batch, question, turn, kind, selected, *, old=None, support=1):
    inputs = batch.inputs
    args = (question, turn)
    full = pw.report_menu(*args, **inputs)
    offer = pw.report_focus(*args, **inputs)
    saved = wire(offer)
    expanded = pw.expand_report(saved, *args, **inputs)
    require(expanded == full and full["ticket"] == offer["ticket"], "expansion changed the menu")
    screen = Screen(tuple(offer["rows"]), offer["prefix"], offer["suffix"], offer["more"])
    names = screen.labels
    labels = tuple(full["labels"])
    require(tuple(s for s in labels if s in names) == names, "lost host order")
    require(bool(set(labels) - set(names)) == screen.more, "wrong expansion control")
    require(screen.words <= Screen(labels).words, "more words than full display")
    answer = pw.answer_report(wire(full), selected, *args, **inputs)
    expected = (
        None
        if selected is None
        else dict(label=selected, status="supported", support=support, opposition=0)
    )
    require(answer == expected, "wrong full reply")
    if selected is None or selected in names:
        reply = pw.answer_focus(saved, selected, *args, **inputs)
        require(reply == answer, "inconsistent short reply")
    else:
        reject(pw.answer_focus, saved, selected, *args, **inputs)
    if old is not None:
        # Use a decline, which is always permitted on the fresh view. An
        # omitted label alone must not explain the old packet being rejected.
        reject(pw.answer_focus, old, None, *args, **inputs)
        reject(pw.expand_report, old, *args, **inputs)
    batch.runs.append(
        dict(
            question=question,
            turn=turn,
            menu=wire(full).decode(),
            focus=saved.decode(),
            selection=selected,
            answer=answer,
            old=old.decode() if old is not None else None,
        )
    )
    return Case(question, kind, selected, Screen(labels), screen), saved


def domain(item, number, vectors):
    with TemporaryDirectory() as folder, ExitStack() as stack:
        desk = _CheckedDesk(Path(folder), stack, item["labels"])
        require(len(item["labels"]) == 7, "expected six names and one hidden report")
        counter = 100 * number
        cases = []
        renewals = []
        for index, label in enumerate(item["labels"][:6]):
            initial = Batch(desk, vectors)
            pair = []
            for kind in ("direct", "indirect"):
                counter += 1
                turn = f"{counter:032x}"
                q = item[kind][index]
                case, saved = exercise(initial, q, turn, kind, label)
                cases.append(case)
                pair.append((q, turn, saved))
            desk.visible.remove(index)
            removed = Batch(desk, vectors)
            for q, turn, saved in pair:
                case, _ = exercise(removed, q, turn, "withdrawn", None, old=saved)
                require(label not in case.full.labels, "withdrawn report visible")
                cases.append(case)
            desk.grants[index]["generation"] += 1
            desk.visible.add(index)
            renewed = Batch(desk, vectors)
            for q, turn, saved in pair:
                _, recent = exercise(renewed, q, turn, "renewed", label, old=saved)
                renewals.append((q, turn, label, recent))

        q, turn, label, recent = renewals[-1]
        approve(desk.source, desk.queue, desk.goals[5], len(desk.edits))
        changed = Batch(desk, vectors)
        exercise(changed, q, turn, "corrected", label, old=recent, support=2)
        for kind in ("unclear", "missing"):
            for q in item[kind]:
                counter += 1
                case, _ = exercise(changed, q, f"{counter:032x}", kind, None)
                cases.append(case)
        return cases


def replay(*, peer=False):
    data = json.loads((HERE / "cases.json").read_text(encoding="utf8"))
    vectors = [] if peer else None
    cases = [c for i, entry in enumerate(data) for c in domain(entry, i, vectors)]
    require(len(data) == 8 and len(cases) == 224, "wrong number of cases")
    require(len({c.question for c in cases}) == 128, "missing or duplicate request")
    if not peer:
        return cases, None
    result = run(
        ["node", HERE / "peer.mjs"],
        input=wire(vectors),
        capture_output=True,
        check=True,
        timeout=120,
    )
    counts = json.loads(result.stdout)
    require(
        counts == dict(offers=328, answers=200, declined=128, stale=200, blocked=200),
        "peer mismatch",
    )
    return cases, counts
