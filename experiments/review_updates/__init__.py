"""Replay every display and compare four ways to flag unresolved review notes."""

from collections import Counter
from hashlib import sha256
from itertools import groupby

from premisewire import WireError, canonical, recheck
from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture

from ..recheck import _FIELDS, _control, _observation
from ..review_batch import _head
from ..routing.corpus import questions


def _routing():
    """Show each note on every observation after its opening, even while access is withheld."""
    for case, group in groupby(questions(), key=lambda q: q.group):
        originals = list(group)
        samples = originals[0].samples
        notes = [
            dict(
                id="note-" + q.key,
                instance="original",
                opening=_head(case, samples, q.opening),
                baseline=samples[q.baseline - 1]["fingerprint"],
                select=q.select,
                grant=q.grant,
                confirmed=q.confirmed,
            )
            for q in originals
        ]
        first = min(q.opening for q in originals) + 1
        displays = [
            (r, [n for n in notes if n["opening"]["revision"] < r])
            for r in range(first, len(samples) + 1)
        ]
        yield case, samples, displays


def _samples(run, states):
    """Each symbol is a new attempt with passing or failing Tests, or a gap."""
    outcomes = {"P": "success", "F": "failure"}
    return [
        None
        if state == "-"
        else _capture(run, "a" * 40, 90281, rev, "success", outcomes[state], "success")
        for rev, state in enumerate(states, 1)
    ]


def _note(case, samples, key, select, opening=1, baseline=1):
    return dict(
        id=key,
        instance="original",
        opening=_head(case, samples, opening),
        baseline=samples[baseline - 1]["fingerprint"],
        select=select,
        grant="both",
        confirmed=select,
    )


def _scripted():
    # The visit from R5 to R7 skips a failure. R3 is displayed twice.
    samples = _samples(9131, "PPFPPFPFF")
    notes = [
        _note("reruns", samples, "brief", "status"),
        _note("reruns", samples, "handoff", "both"),
        _note("reruns", samples, "archive", "receipt", opening=2),
        _note("reruns", samples, "current", "receipt", opening=2, baseline=2),
    ]
    yield "reruns", samples, [(r, notes) for r in (2, 3, 3, 4, 5, 7, 8, 9)]

    # Cross an unseen gap, then a status change after recovery. R9 and R11
    # are both outages but an observation arrived between those displays.
    samples = _samples(9132, "PF-FF-FP-P-F")
    notes = [_note("gaps", samples, s, s) for s in ("status", "receipt")]
    yield "gaps", samples, [(r, notes) for r in (2, 3, 3, 4, 5, 7, 8, 9, 11, 12)]

    # Hold the evidence fixed. A sibling keeps the same access throughout.
    samples = _samples(9133, "PF")
    brief = _note("access", samples, "brief", "status")
    receipt = _note("access", samples, "audit", "receipt")
    displays = []
    for grant, confirmed in [
        ("both", "status"),
        ("status", "status"),
        ("none", "status"),
        ("none", "status"),
        ("receipt", "status"),
        ("status", None),
        ("status", "receipt"),
        ("status", "both"),
        ("status", "status"),
    ]:
        displays.append((2, [brief | dict(grant=grant, confirmed=confirmed), receipt]))
    # Deliberately reuse a public ID with fresh host state for the replacement.
    displays.append((2, [brief | dict(instance="replacement", grant="status"), receipt]))
    yield "access", samples, displays


def _reference(samples, note, prior):
    """Compute the decision and attention directly from jobs and the display schedule."""
    select, grant, confirmed = note["select"], note["grant"], note["confirmed"]
    start = note["opening"]["revision"]
    rows = []
    if grant in (select, "both") and confirmed == select:
        base = next(s for s in samples[:start] if s and s["fingerprint"] == note["baseline"])
        rows = [_observation(base, s) for s in samples[start - 1 :]]
    decision = dict(id=note["id"], **_control("jobs", rows, select, grant, confirmed))
    if decision["action"] == "retain":
        return decision, "clear"
    if prior is None:
        return decision, "first"
    if (grant, confirmed) != (prior["grant"], prior["confirmed"]):
        return decision, "access"

    # Include the last display itself. Two equal endpoints can hide an
    # intermediate change. A held note has no observations to compare.
    window = rows[prior["revision"] - start :]
    if len(window) > 1 and None in window:
        return decision, "outage"
    for field in _FIELDS[select]:
        if len({row[field] for row in window if row is not None}) > 1:
            return decision, "transition"
    return decision, "repeat"


def _checkpoint(note, revision, digest):
    """Check the exact host record, including terminal displays with no later replay."""
    grant, confirmed = note["grant"], note["confirmed"]
    if grant not in (note["select"], "both") or confirmed != note["select"]:
        revision = digest = None
    identity = [note[key] for key in ("id", "instance", "opening", "baseline", "select")]
    fields = ["premisewire/review-display/1", *identity, grant, confirmed, revision, digest]
    tag = sha256(canonical(fields).encode()).hexdigest()
    return dict(grant=grant, confirmed=confirmed, revision=revision, digest=digest, tag=tag)


def _replay(case, samples, displays):
    previous, checkpoints, flagged = {}, {}, set()
    for visit, (revision, notes) in enumerate(displays, 1):
        history = samples[:revision]
        feed = build_feed(case_id=case, samples=history)
        keys = [(n["id"], n["instance"]) for n in notes]
        queue = [n | dict(seen=checkpoints.get(k)) for k, n in zip(keys, notes, strict=True)]
        results = recheck.review_updates(
            canonical(feed).encode(), case_id=case, expected=feed["digest"], notes=queue
        )
        for key, note, result in zip(keys, notes, results, strict=True):
            prior = previous.get(key)
            decision, trigger = _reference(history, note, prior)
            expected = {"clear": "clear", "repeat": "open"}.get(trigger, "new")
            checkpoint = _checkpoint(note, revision, feed["digest"])
            actual = result["attention"]
            if result != dict(**decision, attention=expected, checkpoint=checkpoint):
                raise ValueError(f"job reference mismatch at {case} display {visit} for {key[0]}")
            unresolved = decision["action"] != "retain"
            policies = dict(
                every=unresolved,
                first=unresolved and key not in flagged,
                different=unresolved and (not prior or prior["decision"] != decision),
                interval=actual == "new",
            )
            if unresolved:
                flagged.add(key)
            checkpoints[key] = result["checkpoint"]
            previous[key] = dict(
                revision=revision,
                grant=note["grant"],
                confirmed=note["confirmed"],
                decision=decision,
            )
            yield dict(
                case=case,
                visit=visit,
                revision=revision,
                previous=prior["revision"] if prior else None,
                instance=note["instance"],
                select=note["select"],
                grant=note["grant"],
                confirmed=note["confirmed"],
                **decision,
                attention=actual,
                trigger=trigger,
                flags=[method for method, show in policies.items() if show],
            )


def _group(cases, details):
    rows = []
    for case, samples, displays in cases:
        rows.extend(_replay(case, samples, displays))
    wanted = {i for i, r in enumerate(rows) if r["trigger"] not in ("clear", "repeat")}
    methods = {}
    for method in ("every", "first", "different", "interval"):
        flags = {i for i, r in enumerate(rows) if method in r["flags"]}
        methods[method] = dict(
            flags=len(flags), missed=len(wanted - flags), redundant=len(flags - wanted)
        )
    report = dict(
        cases=len({r["case"] for r in rows}),
        notes=len({(r["case"], r["id"], r["instance"]) for r in rows}),
        displays=len({(r["case"], r["visit"]) for r in rows}),
        checks=len(rows),
        attention=Counter(r["attention"] for r in rows),
        triggers=Counter(r["trigger"] for r in rows),
        methods=methods,
    )
    if details:
        report["details"] = rows
    return report


def _controls():
    """Use genuine checkpoints from other histories or note lifetimes."""
    samples = _samples(9134, "PFP")
    original = _note("checks", samples, "brief", "status")
    neighbor = _note("checks", samples, "audit", "receipt")

    def display(history, note):
        feed = build_feed(case_id="checks", samples=history)
        return recheck.review_updates(
            feed,
            case_id="checks",
            expected=feed["digest"],
            notes=[neighbor | dict(seen=None), note],
        )[1]["checkpoint"]

    seen = display(samples, original | dict(seen=None))
    returning = original | dict(seen=seen)
    rejected = []
    for name, history, note in [
        ("fork", [samples[0], None, samples[-1]], returning),
        ("rollback", samples[:2], returning),
        ("other_id", samples, returning | dict(id="another")),
        ("reused_id", samples, returning | dict(instance="replacement")),
    ]:
        display(history, note | dict(seen=None))
        try:
            display(history, note)
        except WireError:
            rejected.append(name)
        else:
            raise ValueError(f"unexpected acceptance of {name}")
    return rejected


def benchmark(*, details=False):
    """Count note displays, keeping the original corpus separate from scripted controls."""
    return dict(
        routing=_group(_routing(), details),
        scripted=_group(_scripted(), details),
        rejected=_controls(),
    )
