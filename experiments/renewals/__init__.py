"""Measure the evidence and control messages for replacing a pending report."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import canonical
from premisewire.observer import feed_delta, restore_feed
from premisewire.protocol import decode
from premisewire.run_patch import feed_patch, inspect_patch, restore_patch

from .cases import CASE, CASES, PASSED, START, _sample, feed, timeline
from .desks import GOLD, Handoff, refused, require

_METHODS = ("full", "delta", "patch", "endpoint")


class _Traffic:
    def __init__(self):
        self.messages = []
        self.rows = 0
        self.missing_rows = 0
        self.fallback = False

    def send(self, packet):
        wire = canonical(packet).encode()
        self.messages.append(wire)
        if "steps" in packet:
            self.rows += sum(len(s["rows"]) for s in packet["steps"] if s)
        else:
            for sample in packet.get("samples", []):
                if sample is not None:
                    jobs = sample["jobs"].values()
                    self.rows += len(jobs)
                    self.missing_rows += sum(j["status"] == "missing" for j in jobs)
        return wire

    def receive(self, method, desk, base, target, conflict):
        observer = desk.observer
        pins = dict(case_id=CASE, expected=target["digest"])
        if method in ("delta", "patch"):
            if method == "delta":
                make, restore, apply = feed_delta, restore_feed, observer.apply_delta
            else:
                make, restore, apply = feed_patch, restore_patch, observer.apply_patch
            payload = self.send(make(target, since=desk.since))
            if conflict:
                # The on-disk cache was replaced after acknowledgement. Its last
                # sample still agrees. Neither the desk nor its trusted pin changed.
                other = feed(_sample(1, tests="queued", docs="in_progress"), PASSED)
                require(other["digest"] != base["digest"], "invalid conflict fixture")
                with refused("conflicting prefix"):
                    restore(payload, base=other, **pins)
                with refused("conflicting publication"):
                    apply(payload, base=other, **pins)
                require(desk.head() == desk.since, "conflict changed committed head")
                self.fallback = True
            else:
                rebuilt = restore(payload, base=base, **pins)
                head = apply(payload, base=base, **pins)
                require(head["outcome"] == "advanced", "incremental update was not published")
                return rebuilt
        # A separate response from the trusted collector. The full feed must
        # still match the database prefix as well as the independent target pin.
        payload = self.send(target)
        head = observer.apply(payload, **pins)
        require(head["outcome"] == "advanced", "full update was not published")
        return decode(payload)


def _run(root, name, method, base, target):
    trial = Handoff(root, base)
    traffic = _Traffic()
    if method == "endpoint":
        sample = target["samples"][-1]
        reply = dict(revision=len(target["samples"]), status=sample["status"] if sample else None)
        observed = decode(traffic.send(reply))
        if observed["status"] == PASSED["status"]:
            # Negative control only. A dashboard copies its earlier answer
            # without contacting the desks. Never reopen the old offer.
            require(base["digest"] != target["digest"], "expected an expired publication")
            return traffic, "stale", None, None, 0, 0

    decisions = []
    for role, desk in (("producer", trial.source), ("recipient", trial.target)):
        old_ticket = desk.ticket
        rebuilt = traffic.receive(
            method, desk, base, target, name == "wrong_cache" and role == "recipient"
        )
        require(canonical(rebuilt) == canonical(target), "evidence differs from full computation")
        require(desk.head()["digest"] == target["digest"], "publication differs")
        with refused("stale ticket"):
            desk.exchange.offer("unexpected", **desk.inputs)
        decisions.append(desk.prepare(rebuilt, revoked=name == role + "_revoked"))
        require(desk.ticket != old_ticket, "ticket survived an update")
    require(trial.source.ticket != trial.target.ticket, "desks shared a ticket")
    trial.retire(name == "lost_ack")

    # The host waits on an unavailable head. A request to investigate
    # the live build can coexist with an authorized historical statement.
    if name in ("producer_revoked", "recipient_revoked"):
        denied = int(name == "recipient_revoked")
        require(decisions[denied] == ["deny", "deny"], "missing local withdrawal")
        require(decisions[1 - denied] == ["retain", "retain"], "wrong desk lost access")
        review = proof = "deny"
    else:
        require(decisions[0] == decisions[1], "different follow-up decisions at the two desks")
        review, proof = decisions[0]
    renew = all(status in ("retain", "ask") for pair in decisions for status in pair)
    trial.finish(renew)
    return (
        traffic,
        "renewed" if renew else "held",
        review,
        proof,
        trial.control,
        len(trial.nonces) - 2,
    )


def _history(target, base):
    """Score the patch's explanation against the independently read job records."""
    history = timeline(target)
    packet = feed_patch(
        target,
        since=dict(case=CASE, revision=2, fingerprint=PASSED["fingerprint"], digest=base["digest"]),
    )
    result = inspect_patch(packet, base=base, case_id=CASE, expected=target["digest"])
    for item, event in zip(history[1:], result["events"], strict=True):
        require(item["revision"] == event["revision"], "missing revision")
        if item["status"] == "unavailable":
            require(event["kind"] == "outage", "missed outage")
        else:
            require(
                item["changed_jobs"] == event["jobs"]
                and event["receipt_current"] is (not item["proof_changed"])
                and item["status"] == event["after"],
                "inconsistent event",
            )
    return history


def benchmark(*, details=False, compressed=False):
    """Every comparison gets new independent stores, never a copied ticket."""
    if compressed:
        import zlib

    base = feed(START, PASSED)
    methods = {method: Counter() for method in _METHODS}
    panel = {}
    for name, (suffix, review, proof, renew, reason) in CASES.items():
        target = feed(START, PASSED, *suffix)
        history = _history(target, base)
        changed = sum(len(event["changed_jobs"]) for event in history)
        # A newly missing job needs no row. Reruns reset the entire roster.
        # Explicit missing placeholders carry bytes but repeat no job facts.
        needed = sum(
            sample["jobs"][job]["id"] is not None
            for event, sample in zip(history[1:], suffix, strict=True)
            for job in event["changed_jobs"]
        )
        rows = {}
        for method in _METHODS:
            with TemporaryDirectory() as tmp:
                traffic, outcome, verdict, receipt, control, probes = _run(
                    Path(tmp), name, method, base, target
                )
            shortcut = method == "endpoint" and history[-1]["status"] == "supported"
            expected = "stale" if shortcut else "renewed" if renew else "held"
            require(outcome == expected, f"unexpected outcome for {name} / {method}")
            if not shortcut:
                require((review, proof) == (verdict, receipt), "incorrect follow-up")
            repeated = traffic.rows - traffic.missing_rows - (0 if shortcut else 2 * needed)
            require(repeated >= 0, "skipped required evidence")
            row = rows[method] = dict(
                outcome=outcome,
                bytes=sum(map(len, traffic.messages)),
                requests=len(traffic.messages),
                rows=traffic.rows,
                missing_rows=traffic.missing_rows,
                repeated_rows=repeated,
                fallback=traffic.fallback,
                control_bytes=control,
                probes=probes,
                withdrawn=not shortcut,
                retries=int(not shortcut and name == "lost_ack"),
            )
            if compressed:
                row["zlib_bytes"] = sum(len(zlib.compress(m, 6)) for m in traffic.messages)
            totals = methods[method]
            totals.update({k: int(v) for k, v in row.items() if k != "outcome"})
            for status in ("renewed", "held", "stale"):
                totals[status] += int(outcome == status)
        panel[name] = dict(
            reason=reason,
            timeline=history,
            review=review,
            proof=proof,
            changed_jobs=changed,
            methods=rows,
        )
    result = dict(cases=len(panel), methods=methods, fields=GOLD)
    if compressed:
        result["zlib"] = zlib.ZLIB_RUNTIME_VERSION
    if details:
        result["details"] = panel
    return result
