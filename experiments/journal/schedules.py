"""Saved openings and costs for the same receiver under different publication schedules."""

from hashlib import sha256

from premisewire import Journal, WireError, canonical, cursor, load_packet, pack

from ..changes.oracle import size
from ..visibility.reference import boundaries, partitions

RECEIVER = "review"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def reject(call, *args, **kwargs):
    try:
        call(*args, **kwargs)
    except WireError:
        return
    raise ValueError("accepted an inconsistent receiver history")


def _hash(value):
    return sha256(canonical(value).encode()).hexdigest()


def pins(receiver, report):
    """Derive every expected pin from the reference application, outside Journal."""
    chain = [_hash(["premisewire/journal/1", receiver, report["before_snapshot"]])]
    for step in report["steps"]:
        chain.append(_hash([chain[-1], step["kind"], step["events"], step["snapshot"]]))
    return tuple(chain)


def checked(journal, goal, report, events):
    by_id = {e.id: e for e in events}
    ids = [k for s in report["steps"] for k in s["events"]]
    require(journal.receiver == RECEIVER, "wrong receiver")
    require(journal.events == tuple(by_id[k] for k in ids), "wrong events")
    require(journal.pins == pins(RECEIVER, report), "wrong pin history")
    require(journal.snapshot == report["after_snapshot"], "wrong closing snapshot")
    require(journal.visibility(goal) == report, "wrong decision history")


def costs(policy, opening, closing, log, full, delta, cached):
    """Charge the 32-byte out-of-band target once. All three frames include the base."""
    suffix = closing[len(opening) :]
    old_text = sum(len(e.evidence.encode()) for e in opening)
    new_text = sum(len(e.evidence.encode()) for e in suffix)
    require(len(full) == 36 + 5 * len(closing) + old_text + new_text, "full bytes")
    require(len(delta) == 36 + 5 * len(suffix) + new_text, "suffix bytes")
    require(len(cached) == 36 + len(suffix), "cached bytes")
    # Two cache misses. Either fetch a complete snapshot or extend the opening
    # using an ordinary PWB1 suffix. Actually check both against the same head.
    cold = pack(policy, closing)
    refresh = pack(policy, closing, cursor(policy, opening))
    for base, packet in (((), cold), (opening, refresh)):
        require(set(load_packet(policy, base, packet)) == set(closing), "cache fill differs")
    return dict(
        full=32 + len(full),
        delta=32 + len(delta),
        cached=32 + len(cached),
        with_fill=32 + len(cached) + len(cold),
        with_refresh=32 + len(cached) + len(refresh),
        local_log=size(log),
        old_text=old_text,
        new_text=new_text,
    )


def schedules(ref):
    """Enumerate every split in fixture order and every proper nonempty starting point."""
    events = tuple(ref.events.values())
    for groups in partitions(events):
        bounds = boundaries(groups)
        journal = Journal(ref.policy, RECEIVER, events, boundaries=bounds)
        report, log = ref.report((), bounds)
        yield groups, journal, report, log


def _gap(ref, groups, cut, source, expected):
    """Hide the cut between two commits while keeping all messages and the final snapshot."""
    hidden = boundaries(groups, lost=cut)
    events = tuple(ref.events.values())
    gap = Journal(ref.policy, RECEIVER, events, boundaries=hidden)
    report, _ = ref.report((), hidden)
    target = pins(RECEIVER, report)[-1]
    start = Journal(ref.policy, RECEIVER)
    data = gap.update()
    received = start.apply(data, target=target)
    checked(received, ref.goal, report, events)
    require(received.snapshot == source.snapshot and target != source.pin, "gap lost")
    reject(gap.update, since=source.pins[cut])
    reject(start.apply, data, target=source.pin)
    reject(start.apply, source.update(cached=True), target=target, cache=events)
    # Same groups and same event order as the gap. Only the publication claim differs.
    merged = [dict(row, kind="commit") for row in hidden]
    guess = Journal(ref.policy, RECEIVER, events, boundaries=merged)
    reject(start.apply, guess.update(), target=target)
    claims = report["findings"]
    require(all(v == "unknown" or v == expected[k] for k, v in claims.items()), "false finding")
    return sum(v == "unknown" for v in claims.values())


def _regroup(ref, groups, cut, opening, start, delta, cached):
    """Two saved openings with the same receiver and snapshot but different prior grouping."""
    if len(opening) == 1:
        return 0
    if cut == 1:
        prior = (opening[:1], opening[1:])
    else:
        prior = groups[: cut - 2] + (groups[cut - 2] + groups[cut - 1],)
    other = Journal(ref.policy, RECEIVER, opening, boundaries=boundaries(prior))
    require(
        other.snapshot == start.snapshot and other.pin != start.pin, "opening not distinguished"
    )
    # Even a valid target for the alternate schedule must reject the wrong starting pin.
    expected, _ = ref.report((), boundaries(prior + groups[cut:]))
    target = pins(RECEIVER, expected)[-1]
    reject(other.apply, delta, target=target)
    reject(other.apply, cached, target=target, cache=tuple(ref.events.values()))
    return 1


def _control_bytes(ref, steps):
    """Derive every cached byte from the reference grouping, without using evidence."""
    writers = sorted(ref.policy.sources)
    controls = bytearray()
    for step in steps:
        controls.extend(writers.index(ref.events[key].agent) for key in step["events"])
        controls[-1] |= 0x80
    return controls


def measure(ref, counts, totals):
    """Each row is one suffix transfer from an already reviewed publication."""
    events = tuple(ref.events.values())
    root = Journal(ref.policy, RECEIVER)
    other = Journal(ref.policy, "other")
    rows = []
    for groups, source, report, log in schedules(ref):
        chain = pins(RECEIVER, report)
        full = source.update()
        whole = root.apply(full, target=chain[-1])
        checked(whole, ref.goal, report, events)
        reject(other.apply, full, target=pins("other", report)[-1])
        counts.update(histories=1, wrong_receiver=1)
        opening = ()
        for cut, group in enumerate(groups[:-1], 1):
            opening += group
            start = Journal(ref.policy, RECEIVER, opening, boundaries=boundaries(groups[:cut]))
            require(start.pin == chain[cut], "opening pin mismatch")
            delta = source.update(start.pin)
            cached = source.update(start.pin, cached=True)
            suffix, _ = ref.report(opening, boundaries(groups[cut:]))
            controls = _control_bytes(ref, suffix["steps"])
            require(
                cached == b"PWC1" + bytes.fromhex(chain[cut]) + controls, "unexpected cache data"
            )
            for wire, cache in ((delta, None), (cached, events)):
                received = start.apply(wire, target=chain[-1], cache=cache)
                checked(received, ref.goal, report, events)
                require(received.visibility(ref.goal, since=start.pin) == suffix, "suffix mismatch")
            reject(start.apply, cached, target=chain[-1], cache=opening)
            unknown = _gap(ref, groups, cut, source, report["findings"])
            regrouped = _regroup(ref, groups, cut, opening, start, delta, cached)
            amounts = costs(ref.policy, opening, events, log[cut + 1 :], full, delta, cached)
            counts.update(
                suffixes=1,
                old_events=len(opening),
                new_events=len(events) - len(opening),
                new_commits=len(groups) - cut,
                incomplete_cache=1,
                gap_unknowns=unknown,
                lost_cut_rejected=1,
                gap_as_complete_rejected=1,
                complete_as_gap_rejected=1,
                guessed_merge_rejected=1,
                regrouped_openings=regrouped,
                delta_smaller=amounts["delta"] < amounts["full"],
                refresh_larger=amounts["with_refresh"] > amounts["delta"],
                cached_larger_than_log=amounts["cached"] > amounts["local_log"],
                delta_larger_than_log=amounts["delta"] > amounts["local_log"],
            )
            totals.update(amounts)
            rows.append(
                dict(
                    case=ref.name,
                    groups=[len(g) for g in groups],
                    cut=cut,
                    bytes=amounts,
                    findings=suffix["findings"],
                    gap_unknowns=unknown,
                )
            )
    return rows
