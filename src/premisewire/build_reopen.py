"""Reopen two dependent archive answers under current, independently supplied grants."""

from collections.abc import Callable
from dataclasses import dataclass

from ._build_conditions import _choose
from .build_answer import _relation
from .build_explanation import _verified_views
from .build_followup import _capture, _consistent, _match, _packet, _reply
from .build_refresh import _answer, _digest, _validate_authority
from .build_review import MAX_BUILD_CONTEXT, _copy
from .model import WireError
from .protocol import MAX_PACKET, _hash, canonical, decode

MAX_BUILD_REOPEN = 4096
_ACCEPT = object()


def _pair(value):
    state = _copy(value, MAX_BUILD_REOPEN, "follow-up authority")
    if (
        type(state) is not dict
        or state.keys() != {"format", "first", "second"}
        or state["format"] != "premisewire/build-followup-authority/1"
    ):
        raise WireError("expected decisions for both archive questions")
    for key in ("first", "second"):
        _validate_authority(state[key])
    return state


def _fields(data):
    _packet(data)
    doc = decode(data)
    if (
        type(doc) is not dict
        or not _digest(doc.get("grant"))
        or doc.get("answer") not in ("before", "together", "after", None)
    ):
        raise WireError("expected a checked archive answer")
    return doc["grant"], doc.get("answer")


@dataclass
class _Chain:
    report: dict
    prior: dict
    plan: dict
    reply: dict
    desks: dict

    def bookmark(self, state):
        return dict(
            format="premisewire/build-followup-bookmark/1",
            context=self.report["context"],
            explanation=_hash(self.report),
            first=_hash(self.prior),
            plan=_hash(self.plan),
            answer=_hash(self.reply),
            authority=state,
        )

    def check_scope(self, state, accepted=None):
        # A new first grant can only be used to obtain a new first answer.
        # The second authority may already refer to a replacement plan.
        a, b = state["first"], state["second"]
        if a["grant"]["explanation"] != _hash(self.report):
            raise WireError("first grant does not cover this explanation")
        if accepted is not None and a["grant"] != accepted["first"]["grant"]:
            return
        if b["grant"]["explanation"] != _hash(self.plan):
            raise WireError("second grant does not cover this plan")
        if self.report["question"]["side"] == self.plan["question"]["side"] and any(
            a["permission"][k] != b["permission"][k] for k in ("archive", "revision", "target")
        ):
            raise WireError("one desk requires the same journal and revision for both answers")

    def bind(self, state):
        if _skip(state, self.report["context"]) or any(
            _hash(state[key]["grant"]) != packet["grant"]
            for key, packet in (("first", self.prior), ("second", self.reply))
        ):
            raise WireError("the accepted permissions must cover both answers")
        self.check_scope(state)
        return self.bookmark(state)


def _chain(answer, plan, first, explanation, left, right, expected):
    # Reconstruct the entire historical chain without any retired permissions.
    _packet(plan)
    grant, relation = _fields(first)
    next_grant, next_relation = _fields(answer)
    report, a, b = _verified_views(explanation, left, right, expected)
    if not report["question"] or relation is None:
        raise WireError("expected a complete first answer")
    prior = _match(first, _answer(report, grant, relation))
    if prior["updated"]["evidence"] != "uncertain":
        raise WireError("the first answer already settles the comparison")
    proposal = _match(plan, _choose(prior, a, b))
    reply = _match(answer, _reply(proposal, next_grant, next_relation))
    return _Chain(report, prior, proposal, reply, dict(left=a, right=b))


def _skip(pair, context):
    both = pair["first"], pair["second"]
    if any(item["context"] != context for item in both):
        return "recaptured"
    if any(item["grant"] is None for item in both):
        return "withdrawn"
    return None


def _advance(saved, opening):
    for key in ("first", "second"):
        old, fresh = saved[key], opening[key]
        a, b = old["grant"], fresh["grant"]
        if (
            fresh["generation"] < old["generation"]
            or (fresh["generation"] == old["generation"] and fresh != old)
            or a["archive"] != b["archive"]
            or b["revision"] < a["revision"]
            or (
                b["revision"] == a["revision"]
                and (a != b or fresh["permission"] != old["permission"])
            )
        ):
            raise WireError("expected current permissions and monotone archive revisions")


def _pinned_inputs(left, right, expected, bookmark):
    # Preserve an independent value and encoding once per input. Equality
    # catches changed container types, and canonical bytes distinguish true
    # from 1. Rebuilding the journals at every callback is unnecessary.
    pins = []
    for value, limit, label in (
        (left, MAX_PACKET, "left history"),
        (right, MAX_PACKET, "right history"),
        (expected, MAX_BUILD_CONTEXT, "build context"),
        (None if bookmark is _ACCEPT else bookmark, MAX_BUILD_REOPEN, "follow-up bookmark"),
    ):
        copy = _copy(value, limit, label)
        pins.append((value, copy, canonical(copy)))

    def unchanged():
        try:
            if all(value == copy and canonical(value) == text for value, copy, text in pins):
                return
        except (ValueError, TypeError, RecursionError):
            pass
        raise WireError("original inputs changed while checking both answers")

    return unchanged


def _run(answer, plan, first, explanation, left, right, *, expected, bookmark, authority, read):
    chain = _chain(answer, plan, first, explanation, left, right, expected)
    accepting = bookmark is _ACCEPT
    if not accepting:
        saved = _copy(bookmark, MAX_BUILD_REOPEN, "follow-up bookmark")
        if type(saved) is not dict:
            raise WireError("expected the original follow-up bookmark")
        approved = _pair(saved.get("authority"))
        if canonical(chain.bind(approved)) != canonical(saved):
            raise WireError("the protected bookmark differs from the saved answers")

    unchanged = _pinned_inputs(left, right, expected, bookmark)
    samples = []

    def sample():
        try:
            value = authority()
        except Exception:
            raise WireError("could not read both archive decisions") from None
        pair = _pair(value)
        unchanged()
        samples.append(_hash(pair))
        return pair

    opening = sample()
    if accepting:
        saved = chain.bind(opening)

    def finish(status, *, first=None, current=None):
        if accepting:
            if status != "current":
                raise WireError("could not confirm both answers at acceptance")
            return saved
        return dict(
            format="premisewire/build-followup-refresh/1",
            bookmark=_hash(saved),
            samples=samples,
            status=status,
            first=first,
            current=current,
        )

    if reason := _skip(opening, chain.report["context"]):
        return finish(reason)
    if not accepting:
        _advance(approved, opening)
        chain.check_scope(opening, approved)

    def observe(key, question):
        state = opening[key]
        rows = []

        def lookup():
            return read(key, state["permission"].copy(), question, chain.desks[question["side"]])

        try:
            relation = _relation(_capture(lookup, rows), state["grant"], question)
            row = rows[0]
        except WireError:
            relation, row = None, None
        # Never start the next read after a changed sample, even when
        # the preceding lookup failed or happened to yield the same order.
        unchanged()
        if sample() != opening:
            return "changed", None, None
        if row is None:
            return "unavailable", None, None
        return None, row, relation

    problem, old, relation = observe("first", chain.report["question"])
    if problem:
        return finish(problem)
    fresh = _answer(chain.report, _hash(opening["first"]["grant"]), relation)
    if fresh != chain.prior:
        return finish("replan", first=fresh)

    question = chain.plan["question"]
    problem, row, relation = observe("second", question)
    if problem:
        return finish(problem)
    try:
        _consistent(old, question, row["first"], chain.desks[question["side"]])
    except WireError:
        return finish("unavailable")
    # Recheck the actual first row, even when the two permissions have
    # remained stable. An unchanged decision does not pin a file in place.
    problem, closing, _ = observe("first", chain.report["question"])
    if problem:
        return finish(problem)
    if closing != old:
        return finish("unavailable")
    current = _reply(chain.plan, _hash(opening["second"]["grant"]), relation)
    return finish("current" if current == chain.reply else "replaced", current=current)


def _readers(lookup, next_lookup):
    def read(key, permission, question, desk):
        return (lookup if key == "first" else next_lookup)(permission)

    return read


def bookmark_build_followup(
    answer: bytes,
    plan: bytes,
    first: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    authority: Callable[[], dict],
    lookup: Callable[[dict], dict],
    next_lookup: Callable[[dict], dict],
) -> dict:
    """Verify both records on acceptance. Store the resulting private bookmark at the host."""
    return _run(
        answer,
        plan,
        first,
        explanation,
        left,
        right,
        expected=expected,
        bookmark=_ACCEPT,
        authority=authority,
        read=_readers(lookup, next_lookup),
    )


def refresh_build_followup(
    answer: bytes,
    plan: bytes,
    first: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    bookmark: dict,
    authority: Callable[[], dict],
    lookup: Callable[[dict], dict],
    next_lookup: Callable[[dict], dict],
) -> dict:
    """Return a current second reply only if its entire dependency chain still holds."""
    return _run(
        answer,
        plan,
        first,
        explanation,
        left,
        right,
        expected=expected,
        bookmark=bookmark,
        authority=authority,
        read=_readers(lookup, next_lookup),
    )


def verify_build_followup_refresh(
    data: bytes,
    answer: bytes,
    plan: bytes,
    first: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    bookmark: dict,
    authority: Callable[[], dict],
    lookup: Callable[[dict], dict],
    next_lookup: Callable[[dict], dict],
) -> dict:
    """Compare the exact refresh bytes against independent live reads."""
    _packet(data)
    result = refresh_build_followup(
        answer,
        plan,
        first,
        explanation,
        left,
        right,
        expected=expected,
        bookmark=bookmark,
        authority=authority,
        lookup=lookup,
        next_lookup=next_lookup,
    )
    return _match(data, result)
