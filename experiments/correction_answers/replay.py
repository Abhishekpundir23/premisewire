"""Deliver actual approved edits through two independently persisted reader histories."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import premisewire as pw

from ..correction_edits.replay import record, wire
from ..journal.schedules import reject, require


def _deliver(step, stores, history):
    initial, first, second, final = history
    local, refresh = stores
    if step == 2:
        for store in stores:
            reject(store.apply, second.update(first.pin), target=second.pin)
            require(store.read().pin == initial.pin, "out-of-order write")
    elif step == 4:
        late = first.update(initial.pin)
        local.apply(late, target=first.pin)
        reject(refresh.apply, late, target=first.pin)
        require(refresh.read().pin == second.pin, "late delivery changed recovered state")
    elif step in (5, 9):
        source, target = (initial, second) if step == 5 else (second, final)
        for store in stores:
            # The passive reader already has the first update at step 5.
            prior = first if store is local and step == 5 else source
            store.apply(target.update(prior.pin), target=target.pin)


def _attempt(operation):
    start = perf_counter_ns()
    try:
        answer = operation()
    except pw.WireError as exc:
        require(str(exc) == "Current correction answer unavailable.", "unexpected disclosure")
        answer = None
    return answer, perf_counter_ns() - start


def _read(step, seq, tip, stores, access, cached):
    local, refresh = stores
    after = access["after"]
    grant = dict(
        scope="correction-answer",
        receiver="desk",
        goal="item.pass",
        after=after.pin,
        pin=tip.pin,
        generation=1 if step < 7 else 2,
    )

    def latest():
        return None if step == 6 else dict(grant)

    calls = []

    def fetch(saved, target):
        calls.append(0)
        require(target == tip.pin and saved != target, "wrong request")
        if step == 1:
            raise OSError("offline")
        frame = tip.update(saved)
        calls[-1] = len(frame)
        return frame

    def passive():
        return pw.correction_answer(current=local.read(), **access, latest=latest)

    def recover():
        return pw.refresh_correction_answer(store=refresh, **access, latest=latest, fetch=fetch)

    # Rotate the order to avoid timing one path consistently after the other.
    if (step + seq) % 2:
        received, read_ns = _attempt(passive)
        caught, refresh_ns = _attempt(recover)
    else:
        caught, refresh_ns = _attempt(recover)
        received, read_ns = _attempt(passive)
    require(len(calls) == int(step in (1, 2, 8)), "unexpected recovery attempts")
    require((received is not None) == (step in (0, 5, 7, 9)), "unexpected local result")
    require((caught is not None) == (step not in (1, 6)), "unexpected refresh result")
    if received is not None:
        require(caught == received, "reader disagreement")
    if step in (0, 5, 9):
        cached = received
    live = latest()
    last = cached if live and cached["generation"] == live["generation"] else None
    pinned = last if last and last["pin"] == live["pin"] else None
    choices = dict(last=last, pinned=pinned, local=received, refresh=caught)
    cost = dict(read_ns=read_ns, refresh_ns=refresh_ns, frame=sum(calls))
    return choices, cost, cached, latest


def run(sequence, index, *, peer=False):
    with TemporaryDirectory() as folder:
        return _trial(sequence, index, Path(folder), peer)


def _trial(sequence, index, folder, peer):
    saved = record(sequence.case, folder)
    policy = pw.Policy(**saved["policy"])
    source = pw.Replica(folder / "writer.db", policy)
    before = pw.Journal(policy, "desk").apply(
        bytes.fromhex(saved["initial"]), target=saved["opening"]
    )
    after = before.apply(bytes.fromhex(saved["delta"]), target=saved["closing"])
    access = dict(
        data=saved["packet"].encode(),
        before=before,
        after=after,
        edit=pw.CorrectionEdit(**saved["edit"]),
        review_id=saved["queue"],
        generation=1,
    )
    history = [after]
    for event in [*sequence.reports(), ("audit", "retract", "audit:2", "The check was a draft.")]:
        source.record(*event)
        history.append(source.journal("desk"))

    def reopen():
        return tuple(
            pw.JournalStore(folder / name, policy, "desk") for name in ("local", "refresh")
        )

    stores = reopen()
    for store in stores:
        store.apply(after.update(), target=after.pin)
    cached = None
    rows = []
    saved["reads"] = []
    for step, position in enumerate((0, 1, 2, 2, 2, 2, 2, 2, 3, 3)):
        tip = history[position]
        if step == 3:
            stores = reopen()
            require(stores[1].read().pin == tip.pin, "restart lost recovery")
        _deliver(step, stores, history)
        choices, cost, cached, latest = _read(step, index, tip, stores, access, cached)
        expected = sequence.reference(step)
        row = choices["refresh"]
        if row:
            require(
                (row["status"], row["support"], row["opposition"]) == expected
                and row["pin"] == tip.pin
                and row["at_edit"] == sequence.case.expected,
                "reference disagreement",
            )
        rows.append((step, expected, tip.pin, choices, cost))
        if peer:
            current = stores[1].read()
            args = dict(access, current=current, latest=latest)
            if row:
                require(pw.verify_correction_answer(wire(row), **args) == row, "invalid answer")
                text = pw.render_correction_answer(**args)
            else:
                reject(pw.render_correction_answer, **args)
                text = None
            saved["reads"].append(
                dict(
                    delta=current.update(after.pin).hex(),
                    pin=current.pin,
                    grant=latest(),
                    answer=wire(row).decode() if row else None,
                    text=text,
                )
            )
    return rows, saved
