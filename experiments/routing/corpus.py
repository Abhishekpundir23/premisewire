"""Sixteen synthetic runs, with a separate job-based reference for each review."""

from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256

from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture
from premisewire.recheck import assess_review


@dataclass(frozen=True)
class Question:
    key: str
    group: str
    split: str
    text: str
    select: str
    grant: str
    confirmed: str | None
    samples: list[dict | None]
    opening: int
    baseline: int
    observations: list[dict | None]
    guidance: dict
    gold: str


@dataclass(frozen=True)
class Note:
    select: str
    text: str
    opening: int = 1
    baseline: int = 1
    grant: str = "both"
    confirmed: str | None = "match"


# Each observation gives the attempt, Build, Tests and optional Docs. None is a gap.
# Positions start at one. The opening is when the note was written. The baseline
# identifies the receipt named by the original question, which can be older.
_DEVELOPMENT = (
    (
        "cove",
        (
            (1, "queued", "skipped", "in_progress"),
            (1, "cancelled", "skipped", "success"),
            (2, "success", "success", "success"),
        ),
        (
            Note("status", "I recorded the required checks' verdict alone.", grant="status"),
            Note("receipt", "My entry says whether we can still cite that receipt."),
            Note("both", "I wrote down the result and whether the receipt still counts."),
            Note(
                "both",
                "My note covers the verdict and receipt validity.",
                opening=2,
                confirmed=None,
            ),
        ),
    ),
    (
        "forge",
        (
            (1, "failure", "cancelled", "success"),
            (2, "failure", "success", "queued"),
            (2, "failure", "success", "failure"),
        ),
        (
            Note("receipt", "I logged only the currency of the original receipt.", grant="receipt"),
            Note("status", "The review line reports the overall check result."),
            Note("both", "I included the verdict and whether the prior receipt applies."),
            Note("status", "My later entry records just the check outcome.", opening=2),
        ),
    ),
    (
        "orchard",
        (
            (1, "success", "in_progress", "success"),
            None,
            (1, "success", "failure", "success"),
            None,
        ),
        (
            Note("both", "I saved the test verdict and the receipt's standing."),
            Note("status", "My note contains just the decision on required checks.", opening=3),
            Note("receipt", "I noted whether that receipt was current.", grant="none"),
            Note(
                "both",
                "I cited the verdict and the receipt's validity together.",
                confirmed="status",
            ),
        ),
    ),
    (
        "stone",
        (
            (1, "success", "success", "success"),
            (2, "success", "queued", "skipped"),
            (2, "success", "timed_out", "skipped"),
        ),
        (
            Note("both", "My summary gives the check result and the receipt's currency."),
            Note("receipt", "I recorded whether the old receipt remained usable."),
            Note("status", "I only included the check verdict.", opening=2),
            Note("status", "I saved just the outcome of the mandatory jobs.", grant="receipt"),
        ),
    ),
)

_HELDOUT = (
    (
        "quill",
        (
            (1, "success", "success", "skipped"),
            (2, "timed_out", "skipped", "success"),
            (3, "success", "success", "success"),
        ),
        (
            Note("status", "All I put in the handoff was the required jobs' verdict."),
            Note("both", "I logged the decision and whether the cited receipt was current."),
            Note(
                "receipt",
                "My line only addresses whether that receipt still applies.",
                grant="receipt",
            ),
            Note("both", "I tracked the outcome and whether that attempt's receipt holds.", 2, 2),
        ),
    ),
    (
        "atlas",
        (
            (1, "queued", "queued", "success"),
            (1, "in_progress", "queued", "success"),
            (1, "failure", "in_progress", "success"),
            (1, "failure", "skipped", "success"),
        ),
        (
            Note("receipt", "That note only tracked whether our receipt was valid."),
            Note(
                "both", "I included both the overall verdict and receipt currency.", grant="status"
            ),
            Note(
                "status",
                "I entered the combined result of Build and Tests.",
                opening=2,
                grant="status",
            ),
            Note("both", "The record covers the verdict and whether our receipt still works."),
        ),
    ),
    (
        "hinge",
        (
            (1, "timed_out", "success", "success"),
            (2, "success", "failure", "skipped"),
            (3, "failure", "failure", "success"),
        ),
        (
            Note("both", "My log shows the check verdict plus the receipt's validity."),
            Note("status", "I saved the overall result for the two mandatory checks."),
            Note("receipt", "Only the receipt's continuing validity went into my entry.", 2, 2),
            Note(
                "receipt",
                "My note is about whether the cited receipt still counts.",
                confirmed=None,
            ),
        ),
    ),
    (
        "cobalt",
        (
            (1, "cancelled", "skipped", "success"),
            (2, "success", "success", "success"),
            (3, "success", "cancelled", "failure"),
        ),
        (
            Note("both", "I recorded the verdict and whether the cited receipt held.", 2, 1),
            Note(
                "receipt",
                "I checked whether the earlier receipt was usable.",
                2,
                1,
                grant="receipt",
            ),
            Note("both", "I noted the outcome and whether the named receipt applied.", 2, 2),
            Note("status", "The verdict on the required pair is all I noted.", opening=2),
        ),
    ),
    (
        "north",
        (
            (1, "in_progress", "success", "failure"),
            (1, "success", "success", "failure"),
            None,
        ),
        (
            Note(
                "receipt", "I wrote down whether the saved receipt was still good.", grant="status"
            ),
            Note("status", "I only logged how the required jobs fared."),
            Note("both", "My entry lists the verdict and whether the receipt holds.", 2, 2),
            Note("receipt", "The record is limited to the validity of our original receipt."),
        ),
    ),
    (
        "valley",
        (
            (1, "success", "failure", "success"),
            None,
            (2, "failure", "cancelled", "success"),
            None,
        ),
        (
            Note(
                "status", "My update is solely about the mandatory checks' result.", grant="status"
            ),
            Note(
                "receipt",
                "I documented whether we could rely on the old receipt.",
                confirmed="both",
            ),
            Note("both", "I saved the decision and whether the receipt was valid.", 3, 3),
            Note("both", "I covered the outcome and the currency of that receipt.", grant="none"),
        ),
    ),
    (
        "dock",
        (
            (1, "queued", "success", "in_progress"),
            None,
            (1, "in_progress", "success", "success"),
            (1, "success", "success", "success"),
        ),
        (
            Note("both", "I entered the verdict with the validity of the cited receipt.", 3, 3),
            Note("receipt", "What I recorded was whether the receipt still served as evidence."),
            Note("status", "The note only reports the required checks' outcome."),
            Note("status", "I logged just the combined verdict in the later note.", opening=3),
        ),
    ),
    (
        "leaf",
        (
            (1, "failure", "queued", "in_progress"),
            (1, "failure", "in_progress", "in_progress"),
            (1, "failure", "cancelled", "in_progress"),
            (1, "failure", "cancelled", "failure"),
        ),
        (
            Note("status", "I noted the overall decision on Build and Tests.", grant="status"),
            Note("both", "I included the result and the validity of that earlier receipt."),
            Note("receipt", "All I tracked was whether that receipt could still be used."),
            Note(
                "both",
                "I wrote down the verdict alongside the receipt's status.",
                opening=3,
                grant="receipt",
            ),
        ),
    ),
    (
        "tide",
        (
            (1, "success", "queued", "queued"),
            (1, "success", "success", "in_progress"),
            (1, "success", "success", "failure"),
        ),
        (
            Note(
                "both", "My entry holds the check result and whether the receipt was current.", 2, 2
            ),
            Note("status", "I reported the overall outcome for the required checks only."),
            Note("both", "I documented the verdict and whether our proof receipt still counted."),
            Note(
                "receipt",
                "I kept a note on whether we could still cite the receipt.",
                grant="receipt",
            ),
        ),
    ),
    (
        "finch",
        (
            (1, "queued", "in_progress", "success"),
            (1, "success", "in_progress", "success"),
            (1, "success", "skipped", "success"),
        ),
        (
            Note("receipt", "I marked whether the original receipt was current evidence."),
            Note("status", "My comment concerns the required jobs' verdict alone.", confirmed=None),
            Note("status", "I saved only the verdict for the two checks."),
            Note(
                "both", "The entry pairs the outcome with whether our receipt still applied.", 2, 1
            ),
        ),
    ),
    (
        "brook",
        (
            (1, "failure", "success", "success"),
            (2, "success", "queued", "in_progress"),
            (2, "success", "in_progress", "success"),
            (2, "success", "success", "success"),
        ),
        (
            Note(
                "both",
                "I logged the mandatory verdict and whether the receipt remained valid.",
                2,
                2,
            ),
            Note("receipt", "My note simply says whether the cited receipt was usable."),
            Note(
                "both",
                "I put the outcome and receipt validity in the same entry.",
                confirmed="receipt",
            ),
            Note("status", "I stated the result of the checks as a whole.", grant="status"),
        ),
    ),
    (
        "larch",
        (
            (1, "success", "skipped", "success"),
            (2, "success", "success", "failure"),
            (3, "cancelled", "cancelled", "cancelled"),
        ),
        (
            Note("status", "My handoff gives the verdict on the required checks alone."),
            Note("both", "I wrote down the check result as well as the receipt's currency."),
            Note("receipt", "I only addressed whether the receipt in question still holds.", 2, 2),
            Note("status", "I tracked just the verdict for these jobs.", 2, 1, grant="none"),
        ),
    ),
)


def _decisive(sample):
    return {
        (name, job["id"], job["conclusion"])
        for name, job in sample["jobs"].items()
        if job["status"] == "completed" and job["conclusion"] in ("success", "failure", "timed_out")
    }


def _observe(samples, baseline):
    """Reconstruct both fields from attempt numbers and job records only."""
    original = samples[baseline - 1]
    facts = _decisive(original)
    result = []
    for sample in samples:
        if sample is None:
            result.append(None)
            continue
        decisive = _decisive(sample)
        if any(conclusion != "success" for _, _, conclusion in decisive):
            status = "refuted"
        elif len(decisive) == 2:
            status = "supported"
        else:
            status = "unknown"
        current = sample["attempt"] == original["attempt"] and decisive == facts
        result.append(dict(status=status, receipt_current=current))
    return result


def _reference(window, select, grant, confirmed):
    """Route by the host's access rules, then compare each selected field over time."""
    if grant not in (select, "both"):
        return "deny", "denied"
    if confirmed != select:
        return "review", "unconfirmed" if confirmed is None else "mismatch"
    if window[-1] is None:
        return "wait", "unavailable"
    if None in window:
        return "review", "interrupted"
    status = select != "receipt" and len({row["status"] for row in window}) > 1
    receipt = select != "status" and len({row["receipt_current"] for row in window}) > 1
    if status and receipt:
        return "both", "changed"
    if status or receipt:
        return "status" if status else "receipt", "changed"
    return "retain", "unchanged"


def _question(group, split, samples, feed, note):
    start, base = note.opening, note.baseline
    if not 1 <= base <= start < len(samples) or not samples[start - 1] or not samples[base - 1]:
        raise ValueError("baseline and opening must be observed before the target")
    confirmed = note.select if note.confirmed == "match" else note.confirmed
    observations = _observe(samples, base)
    gold, reason = _reference(observations[start - 1 :], note.select, note.grant, confirmed)
    prefix = build_feed(case_id=group, samples=samples[:start])
    opening = dict(
        case=group,
        revision=start,
        digest=prefix["digest"],
        fingerprint=samples[start - 1]["fingerprint"],
    )
    guidance = assess_review(
        feed,
        case_id=group,
        expected=feed["digest"],
        opening=opening,
        baseline=samples[base - 1]["fingerprint"],
        select=note.select,
        grant=note.grant,
        confirmed=confirmed,
    )
    changed = {
        "status": ["status"],
        "receipt": ["receipt_current"],
        "both": ["receipt_current", "status"],
    }
    action = "ask" if gold in changed or gold == "review" else gold
    if guidance != dict(action=action, reason=reason, changed=changed.get(gold, [])):
        raise ValueError(f"guidance disagrees with job reference for {group}")
    return Question(
        key=sha256(note.text.encode()).hexdigest()[:16],
        group=group,
        split=split,
        text=note.text,
        select=note.select,
        grant=note.grant,
        confirmed=confirmed,
        samples=deepcopy(samples),
        opening=start,
        baseline=base,
        observations=observations,
        guidance=guidance,
        gold=gold,
    )


def questions() -> tuple[Question, ...]:
    """Bind each paraphrase to one run. Variants of a run never cross splits."""
    rows = []
    for split, groups in [("development", _DEVELOPMENT), ("heldout", _HELDOUT)]:
        for group, states, notes in groups:
            sha = sha256(f"routing-{group}".encode()).hexdigest()[:40]
            samples = [
                None if row is None else _capture(int(sha[:7], 16), sha, 94281, *row)
                for row in states
            ]
            feed = build_feed(case_id=group, samples=samples)
            if feed["samples"] != samples:
                raise ValueError(f"duplicate observation in {group}")
            rows.extend(_question(group, split, samples, feed, note) for note in notes)
    if len(rows) != 64 or len({row.key for row in rows}) != 64:
        raise ValueError("expected 64 different reviewer notes")
    return tuple(rows)
