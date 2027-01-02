"""Rebuild checked report screens, including requests that require a second view."""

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
from ..report_focus.replay import Screen
from ..report_questions.replay import Batch, _CheckedDesk

HERE = Path(__file__).parent


@dataclass(frozen=True)
class Case:
    question: str
    kind: str
    target: str | None
    full: Screen
    first: Screen
    extra: tuple[str, ...]

    @property
    def order(self):
        return self.first.labels + self.extra


def requests(item):
    for kind in ("direct", "indirect"):
        for i, q in enumerate(item[kind]):
            yield kind, i, q
    for i, q in item["outside"]:
        yield "outside", i, q
    for kind in ("unclear", "missing"):
        for q in item[kind]:
            yield kind, None, q


def exercise(batch, question, turn, kind, target):
    args = question, turn
    host = batch.inputs
    menu = pw.report_menu(*args, **host)
    offer = pw.report_focus(*args, **host)
    saved = wire(offer)
    first = Screen(tuple(offer["rows"]), offer["prefix"], offer["suffix"], offer["more"])
    full = Screen(tuple(menu["labels"]))
    packet = None
    extra = ()
    answer = pw.answer_report(wire(menu), target, *args, **host)
    expected = (
        None if target is None else dict(label=target, status="supported", support=1, opposition=0)
    )
    require(answer == expected, "unexpected report")
    if first.more:
        addition = pw.append_reports(saved, *args, **host)
        extra = tuple(addition["labels"])
        packet = wire(addition)
        require(extra == tuple(x for x in full.labels if x not in first.labels), "wrong addition")
    case = Case(question, kind, target, full, first, extra)
    require(len(case.order) == len(set(case.order)) == len(full.labels), "wrong number of names")
    require(set(case.order) == set(full.labels), "unreachable report")
    if packet is not None:
        pair = (case.order.index(target) + 1, target) if target else None
        reply = pw.answer_append(saved, packet, pair, *args, **host)
        require(reply == answer, "slot changed the answer")
    if target is not None and target not in first.labels:
        reject(pw.answer_focus, saved, target, *args, **host)
    batch.runs.append(
        dict(
            question=question,
            turn=turn,
            first=saved.decode(),
            extra=packet.decode() if packet else None,
            target=target,
            answer=answer,
        )
    )
    return case


def interrupt(desk, vectors, original):
    """Change an alternative while the first rows remain authorized."""
    q, turn = original["question"], original["turn"]
    short, addition = original["first"].encode(), original["extra"].encode()
    name = json.loads(addition)["labels"][0]
    index = next(i for i, (_, label) in enumerate(desk.catalog) if label == name)
    for change in ("withdraw", "renew", "correct"):
        if change == "withdraw":
            desk.visible.remove(index)
        elif change == "renew":
            desk.grants[index]["generation"] += 1
            desk.visible.add(index)
        else:
            # Bind the new control to the renewed grant before changing evidence.
            before = desk.capture()
            short = wire(pw.report_focus(q, turn, **before))
            addition = wire(pw.append_reports(short, q, turn, **before))
            approve(desk.source, desk.queue, desk.goals[index], len(desk.edits))
        batch = Batch(desk, vectors)
        reject(pw.append_reports, short, q, turn, **batch.inputs)
        reject(pw.answer_append, short, addition, None, q, turn, **batch.inputs)
        batch.runs.append(
            dict(question=q, turn=turn, first=short.decode(), extra=addition.decode(), stale=True)
        )


def domain(item, number, vectors):
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        desk = _CheckedDesk(Path(tmp), stack, item["labels"])
        require(len(item["labels"]) == 7, "expected six visible names and one hidden")
        initial = Batch(desk, vectors)
        cases = []
        groups = [[] for _ in range(6)]
        for k, (kind, index, q) in enumerate(requests(item)):
            turn = f"{number * 100 + k:032x}"
            target = None if index is None else item["labels"][index]
            cases.append(exercise(initial, q, turn, kind, target))
            if index is not None:
                groups[index].append((q, turn))
        for i, entries in enumerate(groups):
            desk.visible.remove(i)
            removed = Batch(desk, vectors)
            for q, turn in entries:
                case = exercise(removed, q, turn, "withdrawn", None)
                require(item["labels"][i] not in case.order, "withdrawn name visible")
                cases.append(case)
            # Each removal is an independent counterfactual on the initial state.
            desk.visible.add(i)
        original = next(r for r in initial.runs if r["extra"] is not None)
        interrupt(desk, vectors, original)
        return cases


def replay(*, peer=False):
    source = json.loads((HERE / "cases.json").read_text(encoding="utf8"))
    vectors = [] if peer else None
    cases = [c for i, d in enumerate(source) for c in domain(d, i, vectors)]
    require(
        len(source) == 8 and len(cases) == 256 and len({c.question for c in cases}) == 144,
        "wrong fixture size",
    )
    if not peer:
        return cases, None
    child = run(
        ["node", HERE / "peer.mjs"],
        input=wire(vectors),
        capture_output=True,
        timeout=120,
        check=True,
    )
    counts = json.loads(child.stdout)
    require(
        counts
        == dict(
            views=256,
            expanded=sum(c.first.more for c in cases),
            answers=112,
            declines=144,
            stale=24,
            blocked=24,
        ),
        "peer disagrees",
    )
    return cases, counts
