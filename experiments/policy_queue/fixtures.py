"""Synthetic release questions and a trusted host implementation of their decisions."""

from hashlib import sha256

from ..interval.corpus import Case
from ..policy_exchange.scenarios import lookup

_PASS = ("current", "yes")
_FAIL = ("current", "no")
_STEADY = ("continuous", "yes")
_BROKEN = ("continuous", "no")
_MATCH = ("citation", "yes")
_CHANGED = ("citation", "no")
_ATOMS = {"current": "checks.pass", "continuous": "checks.steady", "citation": "citation.matches"}

# Each entry gives one signed conclusion and its conditions, then conditions for
# its opposite where available. A current pass and a past failure can coexist.
_RULES = (
    ("review.required", (_BROKEN,), (_STEADY,)),
    ("release.approved", (_PASS,), (_BROKEN,)),
    ("citation.reusable", (_MATCH,), (_CHANGED,)),
    ("rerun.required", (_FAIL,), (_PASS,)),
    ("incident.open", (_FAIL, _BROKEN), (_STEADY,)),
    ("recovery.observed", (_PASS, _BROKEN), (_STEADY,)),
    ("attestation.refresh", (_CHANGED,), (_MATCH,)),
    ("promotion.ready", (_STEADY, _MATCH), (_FAIL,)),
    ("owner.notify", (_BROKEN, _CHANGED), (_STEADY,)),
    ("rollback.review", (_FAIL, _CHANGED), (_PASS,)),
    ("waiver.requested", (_PASS, _BROKEN, _CHANGED), (_STEADY,)),
    ("artifact.rebuild", (_FAIL,), (_PASS, _MATCH)),
    ("report.replace", (_PASS, _CHANGED), (_MATCH,)),
    ("evidence.archive", (_MATCH, _STEADY), (_CHANGED,)),
    ("canary.eligible", (_PASS, _STEADY), (_FAIL,)),
    ("audit.escalate", (_BROKEN,), (_PASS, _MATCH)),
    ("!merge.allowed", (_FAIL,)),
    ("!cache.valid", (_CHANGED,)),
    ("!autodeploy.enabled", (_BROKEN,)),
    ("!exception.required", (_STEADY,)),
    ("!retry.pending", (_PASS,)),
    ("!review.expired", (_MATCH,)),
    ("!freeze.lifted", (_FAIL, _CHANGED)),
    ("!badge.current", (_BROKEN, _CHANGED)),
    ("build.publish", (_PASS, _STEADY, _CHANGED)),
    ("ticket.update", (_CHANGED,)),
    ("proof.reissue", (_PASS, _CHANGED)),
    ("diagnostics.collect", (_FAIL,)),
    ("attempt.compare", (_BROKEN, _CHANGED)),
    ("retest.successful", (_PASS, _BROKEN)),
    ("manual.unblock", (_PASS, _MATCH)),
    ("handoff.ready", (_PASS, _STEADY)),
)
_INDEX = {rule[0].removeprefix("!"): i for i, rule in enumerate(_RULES)}


def _clauses(index, n):
    head, primary, *opposite = _RULES[index]
    yield f"r{index + 1}", head, primary
    # Keep the same clauses for a given queue length at every policy count.
    # At 32 questions every rule slot is needed for a distinct goal.
    if opposite and index < 32 - n:
        yield f"v{index + 1}", "!" + head, opposite[0]


def _program(slot, n, policies):
    lines = [
        "wire 1 release.review",
        "source observer interval.checked checks.pass checks.steady citation.matches",
    ]
    for index in range(slot, n, policies):
        for name, head, conditions in _clauses(index, n):
            body = " & ".join(
                ("" if value == "yes" else "!") + _ATOMS[field] for field, value in conditions
            )
            lines.append(f"rule {name} {head} <- {body}")
    return ("\n".join(lines) + "\n").encode("ascii")


def request(case: Case, n: int, policies: int) -> tuple[dict, dict[str, bytes]]:
    """Distribute the first n release questions round-robin across distinct files."""
    if (
        type(n) is not int
        or type(policies) is not int
        or not 1 <= n <= 32
        or not 1 <= policies <= min(8, n)
    ):
        raise ValueError("invalid queue dimensions")
    files = {}
    for slot in range(policies):
        program = _program(slot, n, policies)
        files[sha256(program).hexdigest()] = program
    pins = list(files)
    questions = [
        dict(policy=pins[i % policies], goal=_RULES[i][0].removeprefix("!")) for i in range(n)
    ]
    return dict(
        grant=case.grant,
        case=case.feed["case"],
        expected=case.feed["digest"],
        opening=case.opening.copy(),
        epoch=1,
        reviewer="release-desk",
        questions=questions,
    ), files


def direct(case: Case, authority: dict, files: dict[str, bytes]) -> dict:
    """Trusted, static fixture only. No parsing, signature checks or policy engine.

    Look up raw jobs once, then apply the application's table of business
    conditions directly to the three answers. File digests are trusted keys.
    """
    if authority["grant"] != "both" or case.grant != "both":
        return {"action": "deny"}
    facts = lookup(case.feed, authority["opening"])
    questions = authority["questions"]
    fired = {pin: [] for pin in files}
    answers = []
    for item in questions:
        pin, goal = item["policy"], item["goal"]
        signs = set()
        for name, head, conditions in _clauses(_INDEX[goal], len(questions)):
            if all(facts[field] == value for field, value in conditions):
                signs.add("refuted" if head.startswith("!") else "supported")
                fired[pin].append(name)
        status = "conflict" if len(signs) == 2 else next(iter(signs), "unknown")
        answers.append(dict(policy=pin, goal=goal, status=status))
    for names in fired.values():
        names.sort()
    for answer in answers:
        answer["fired"] = fired[answer["policy"]].copy()
    return dict(
        action="checked",
        case=case.feed["case"],
        digest=case.feed["digest"],
        offset=authority["opening"]["revision"],
        revision=len(case.feed["samples"]),
        **facts,
        epoch=authority["epoch"],
        reviewer=authority["reviewer"],
        answers=answers,
    )
