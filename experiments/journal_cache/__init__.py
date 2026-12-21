"""The box office can supply evidence without dictating what the usher saw."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import Journal, JournalStore, Watch, canonical, parse, receipt

from ..journal.schedules import reject, require
from ..journal_session import check

PLAN = "a99e6c585755968979539d94ebbcb6444103d74763c245410a62e8c5b2e8e86a"
FINDING = {"separate": "yes", "atomic": "no", "gap": "unknown"}
MODES = ("inline", "list", "checked")
SOURCE = """wire 1 concert
source registry listed
source office ticket
source gate barred
source venue lighting
rule admit admit <- listed & ticket
rule stop !admit <- barred
registry:1 + listed "Guest list"
office:1 + ticket "Balcony"
office:2 - office:1 "Seat change"
office:3 + ticket "Stalls"
gate:1 + barred "Name match"
gate:2 - gate:1 "Different guest"
venue:1 + lighting "Lobby lights"
"""


def venue(receiver, grouping, length, *, source=SOURCE, extra=False):
    policy, events = parse(source)
    order = [0, 1] if receiver == "usher" else [1, 0]
    order.extend(range(2, length))
    if extra:
        order.append(6)
    ordered = [events[i] for i in order]
    groups = []
    for i, event in zip(order, ordered, strict=True):
        if i == 3 and grouping != "separate":
            groups[-1]["events"].append(event.id)
            if grouping == "gap":
                groups[-1]["kind"] = "gap"
        else:
            groups.append(dict(kind="commit", events=[event.id]))
    return Journal(policy, receiver, ordered, boundaries=groups)


def _cache(mode, history):
    if mode == "list":
        return list(history.events)
    return history if mode == "checked" else None


def _invalid(writer, opening, end, other, mirror, mode):
    frame = end.update(opening.pin, cached=mode != "inline")
    valid = _cache(mode, mirror)
    reject(writer.apply, frame, target=mirror.pin, cache=valid)
    reject(writer.apply, frame, target=other.pin, cache=valid)
    reject(
        writer.apply,
        other.update(opening.pin, cached=mode != "inline"),
        target=end.pin,
        cache=valid,
    )
    reasons = ["source_target", "regrouped_target", "regrouped_frame"]
    if mode != "inline":
        variants = dict(
            old=venue("box", "atomic", 4, source=SOURCE.replace("Balcony", "Circle")),
            new=venue("box", "atomic", 4, source=SOURCE.replace("Stalls", "Circle")),
            missing=venue("box", "atomic", 3),
            unused=venue("box", "atomic", 4, extra=True),
            policy=venue("box", "atomic", 4, source=SOURCE.replace("listed & ticket", "listed")),
        )
        for name, history in variants.items():
            reject(writer.apply, frame, target=end.pin, cache=_cache(mode, history))
            reasons.append(name)
    return reasons


def _receive(view, writer, policy, end, frame, cache, status, facts):
    saved = writer.apply(frame, target=end.pin, cache=cache)
    check(saved, end)
    check(writer.apply(frame, target=end.pin, cache=cache), end)
    reject(writer.apply, frame[:-1], target=end.pin, cache=cache)
    current, report = view.follow(saved, target=end.pin)
    proof = current.receipt("admit")
    require(proof == receipt(policy, end.events, "admit"), "wrong receipt")
    require(proof["status"] == status and set(proof["facts"]) == facts, "wrong evidence")
    return current, report


def _handoff(store, policy, history, grouping, mode):
    opening, end, stop = (venue("usher", history, i) for i in (2, 4, 5))
    other = venue("usher", "atomic" if history == "separate" else "separate", 4)
    source = venue("box", grouping, 4)
    require(end.snapshot == other.snapshot == source.snapshot, "different event sets")
    require(end.events != source.events and end.pin != other.pin, "expected other history")
    view = Watch(opening, ["admit"])
    store.apply(opening.update(), target=opening.pin)
    frame = end.update(opening.pin, cached=mode != "inline")
    with store.session(target=opening.pin) as writer:
        rejected = _invalid(writer, opening, end, other, source, mode)
        check(writer.journal, opening)
        check(store.read(), opening)
        view, move = _receive(
            view,
            writer,
            policy,
            end,
            frame,
            _cache(mode, source),
            "supported",
            {"office:3", "registry:1"},
        )
        require(
            _invalid(writer, opening, end, other, source, mode) == rejected, "retry cases changed"
        )
        check(store.read(), end)
        expected = ["unknown", "supported"] if history == "separate" else ["supported"]
        actual = [s["changes"]["admit"]["status"] for s in move["steps"]]
        require(actual == expected, "imported the box office's order")
        observed = move["answers"]["admit"]["findings"]["returned"]
        require(observed == FINDING[history], "wrong return to supported")
        seen = source.visibility("admit", since=source.pins[2])["findings"]["returned"]
        require(seen == FINDING[grouping], "wrong box office history")
        data = stop.update(end.pin, cached=mode != "inline")
        _, hold = _receive(
            view,
            writer,
            policy,
            stop,
            data,
            _cache(mode, venue("box", grouping, 5)),
            "conflict",
            {"office:3", "registry:1", "gate:1"},
        )
    return [move, hold], rejected, data, stop.pin


def _trial(path, history, grouping, mode):
    policy, _ = parse(SOURCE)
    reports, rejected, retry, pin = _handoff(
        JournalStore(path, policy, "usher"), policy, history, grouping, mode
    )
    # No box-office journal or prior watch is available to this receiver.
    after = venue("usher", history, 6)
    with JournalStore(path, policy, "usher").session(target=pin) as writer:
        saved = writer.journal
        check(writer.apply(retry, target=pin, cache=_cache(mode, saved)), saved)
        _, corrected = _receive(
            Watch(saved, ["admit"]),
            writer,
            policy,
            after,
            after.update(pin),
            None,
            "supported",
            {"office:3", "registry:1"},
        )
    check(JournalStore(path, policy, "usher", read_only=True).read(), after)
    return reports + [corrected], rejected


def study():
    stamp = sha256(Path(__file__).with_name("PLAN.md").read_bytes()).hexdigest()
    require(stamp == PLAN, "the frozen cache plan changed")
    cases = []
    with TemporaryDirectory() as root:
        for history, finding in FINDING.items():
            key = None
            for grouping in FINDING:
                reasons = {}
                for mode in MODES:
                    path = Path(root) / f"{history}-{grouping}-{mode}.db"
                    reports, reasons[mode] = _trial(path, history, grouping, mode)
                    if key is None:
                        key = reports
                    require(key == reports, "report depends on cache provider or format")
                require(reasons["list"] == reasons["checked"], "different refusal cases")
                cases.append(
                    dict(
                        usher=history,
                        box=grouping,
                        returned=finding,
                        refused_per_phase=reasons,
                        sha256=sha256(canonical(key).encode()).hexdigest(),
                    )
                )
    return dict(cases=cases, plan=PLAN)
