"""Compare ordered, all-or-nothing delivery in a scripted two-agent workflow.

Copy sends literal destination records unchecked. Checked sends identical bytes
but requires equality to the receiver's fresh answers. Refs carries independently
issued opaque references. Template has no draft and uses the host's selection
directly. Only the outbound draft is metered, in canonical UTF-8 without LF.
"""

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.protocol import decode
from premisewire.review_desk import ReviewDesk
from premisewire.review_refs import resolve_review_refs, review_refs, review_values

from ..recheck import _observation

_BRIEF = "brief.status"
_AUDIT = "audit.receipt_current"
_FAILURE = "relay.status"
_EXPIRY = "relay.receipt_current"
_PAIR = (_BRIEF, _AUDIT)
_BLOCKED = ("revoke", "confirm", "publish", "damage", "unavailable")
_METHODS = ("copy", "checked", "refs", "template")
_OUTCOMES = ("correct", "wrong", "withheld_valid", "withheld_invalid")


@dataclass(frozen=True)
class _Case:
    id: str
    title: str
    description: str
    request: tuple[str, ...] = _PAIR
    draft: tuple[str, ...] | None = None


_CASES = (
    _Case("ready", "Ready for Mira", "Mira missed a recovery and an earlier receipt expiry."),
    _Case(
        "recovery",
        "Recovery only",
        "Mira saw the failure at revision 2. The build passed at revision 3.",
        (_BRIEF,),
    ),
    _Case(
        "expiry",
        "Receipt only",
        "The original receipt expired at revision 2. Its value is the boolean false.",
        (_AUDIT,),
    ),
    _Case(
        "combined",
        "Two fields on one note",
        "Relay first recorded a failure and an expired receipt at revision 2.",
        (_FAILURE, _EXPIRY),
    ),
    _Case(
        "composed",
        "Approved order",
        "The receiver requested Audit before Brief. The drafter assembled the cells in that order.",
        (_AUDIT, _BRIEF),
    ),
    _Case(
        "swap_note",
        "Wrong note",
        "A genuine failure on Relay replaced the requested recovery on Brief.",
        draft=(_FAILURE, _AUDIT),
    ),
    _Case(
        "swap_field",
        "Wrong field",
        "The drafter chose the receipt on Relay instead of its build status.",
        (_FAILURE, _AUDIT),
        (_EXPIRY, _AUDIT),
    ),
    _Case(
        "reordered",
        "Unapproved order",
        "Both answers are genuine. Their order differs from the receiver's selection.",
        draft=(_AUDIT, _BRIEF),
    ),
    _Case("omitted", "Missing answer", "The draft dropped the receipt expiry.", draft=(_BRIEF,)),
    _Case(
        "duplicate",
        "Repeated answer",
        "The draft repeated Brief in place of Audit.",
        draft=(_BRIEF, _BRIEF),
    ),
    _Case(
        "extra",
        "Unexpected answer",
        "The drafter appended a valid failure on Relay that the receiver did not request.",
        draft=(*_PAIR, _FAILURE),
    ),
    _Case(
        "miswritten",
        "Copy error",
        "The literal draft changed false to true. The reference draft changed one character.",
    ),
    _Case(
        "replacement",
        "Same answers, new desk",
        "A fresh desk issued new tickets for the same history. The visible answers still match.",
    ),
    _Case(
        "other_reviewer",
        "Jo's draft",
        "Jo missed the failure at revision 2. Mira already saw it and needs the recovery at revision 3.",
        (_BRIEF,),
    ),
    _Case("revoke", "Access withdrawn", "The host withdrew permission for Brief during drafting."),
    _Case(
        "confirm",
        "Another ticket confirmed",
        "Audit was confirmed while the drafter prepared Brief. The queue changed.",
        (_BRIEF,),
    ),
    _Case(
        "publish", "New publication", "The host published a fourth revision after drafting started."
    ),
    _Case(
        "damage",
        "Incomplete evidence",
        "The queue lost the packet for Relay, outside the requested cells.",
    ),
    _Case(
        "unavailable", "Missing history", "The feed became unavailable before the report arrived."
    ),
)


def _wire(value):
    return canonical(value).encode()


def _slot(label):
    key, field = label.split(".")
    return dict(id=key, field=field)


def _setup(root, reviewer="mira"):
    """Include a second status note with a genuine but different first change."""
    host, notes = _write_case(root, reviewer)
    relay = dict(notes[2], id="relay", grant="both")
    desk = ReviewDesk(host["database"])
    feed = decode(host["feed"].read_bytes())
    target = dict(case_id=host["case_id"], expected=host["expected"])
    (row,) = desk.prepare(feed, **target, reviewer=reviewer, notes=[relay])
    pending = decode(host["pending"].read_bytes())
    pending.append(dict(id=row["id"], reviewer=reviewer, ticket=row["ticket"]))
    packets = desk.explain_pending_reviews(feed, **target, pending=pending)
    host["pending"].write_bytes(_wire(pending))
    host["packets"].write_bytes(_wire(packets))
    return host, notes


def _answers(host):
    """Use raw jobs, attempts and known display positions. Ignore review packets."""
    samples = decode(host["feed"].read_bytes())["samples"]
    jobs = [_observation(samples[0], sample) for sample in samples]
    # Mira saw the failure at revision 2. All other requested cells start at opening.
    positions = {_BRIEF: 2, _AUDIT: 1, _FAILURE: 1, _EXPIRY: 1}
    if host["reviewer"] == "jo":
        positions = {_BRIEF: 1}
    answers = {}
    for label, start in positions.items():
        slot = _slot(label)
        field = slot["field"]
        before = jobs[start - 1][field]
        for revision, observation in enumerate(jobs[start:], start + 1):
            if observation[field] != before:
                answers[label] = dict(
                    **slot, revision=revision, after=observation[field], now="unverified"
                )
                break
        else:
            raise ValueError("expected a change in the scheduled job history")
    return answers


def _offers(host):
    """Issue each reference separately, before the receiver chooses its layout."""
    answers = _answers(host)
    labels = list(answers)
    if _wire(review_values([_slot(k) for k in labels], **host)) != _wire(list(answers.values())):
        raise ValueError("drafting host disagrees with the independent job history")
    tokens = {}
    for key in labels:
        (tokens[key],) = review_refs([_slot(key)], **host)
    return answers, tokens


def _deliver(method, wire, slots, host):
    if method == "copy":
        return decode(wire)
    try:
        if method == "refs":
            return resolve_review_refs(wire, slots, **host)
        values = review_values(slots, **host)
        if method == "checked" and wire != _wire(values):
            return None
        return values
    except WireError:
        return None


def _trial(case, host, answers, offers):
    # Only the receiver's host selects slots. The drafter can offer other cells.
    slots = [_slot(key) for key in case.request]
    expected = None if case.id in _BLOCKED else [answers[key] for key in case.request]
    origin, refs = offers
    draft = case.draft or case.request
    literal = [origin[k] for k in draft]
    tokens = [refs[k] for k in draft]
    prefix = {"replacement": "old/", "other_reviewer": "jo/"}.get(case.id, "")
    aliases = [prefix + k for k in draft]
    if case.id == "miswritten":
        literal[1] = dict(literal[1], after=True)
        token = tokens[1]
        tokens[1] = token[:3] + ("A" if token[3] != "A" else "B") + token[4:]
        aliases[1] = "damaged/" + aliases[1]

    methods = {}
    for method in _METHODS:
        if method == "template":
            wire, shown = b"", None
            valid = expected is not None
        elif method == "refs":
            wire, shown = _wire(tokens), aliases
            valid = (
                expected is not None
                and not prefix
                and draft == case.request
                and case.id != "miswritten"
            )
        else:
            wire, shown = _wire(literal), literal
            # Identical rows from a different desk can satisfy this value-only contract.
            valid = wire == _wire(expected)
        released = _deliver(method, wire, slots, host)
        if released is None:
            outcome = "withheld_valid" if valid else "withheld_invalid"
        else:
            outcome = "correct" if _wire(released) == _wire(expected) else "wrong"
        methods[method] = dict(
            draft=shown,
            draft_valid=valid,
            bytes=len(wire),
            released=released,
            outcome=outcome,
        )
    return dict(
        id=case.id,
        title=case.title,
        description=case.description,
        slots=slots,
        expected=expected,
        context_changed=bool(prefix),
        scalar_bytes=len(_wire([row["after"] for row in literal])),
        methods=methods,
    )


def _run(root):
    host, _ = _setup(root / "original")
    offered = _offers(host)
    answers = offered[0]
    for case in _CASES:
        receiver, source = host, offered
        if case.id in _BLOCKED:
            receiver, notes = _setup(root / case.id)
            source = _offers(receiver)
            _change(case.id, receiver, notes)
        elif case.id == "replacement":
            receiver, _ = _setup(root / case.id)
            if _wire(_answers(receiver)) != _wire(answers):
                raise ValueError("replacement desk has different historical answers")
        elif case.id == "other_reviewer":
            sender, _ = _setup(root / case.id, "jo")
            source = _offers(sender)
        yield _trial(case, receiver, answers, source)


def benchmark(*, details=False):
    """Score whole reports against independent values and explicit availability.

    A release is wrong on any field, order or length discrepancy or if delivery
    was forbidden. A refusal is scored against each method's own input contract
    at delivery. A local template has no draft, so only availability matters.
    Reference labels in details are display aliases. Sizes use actual tokens.
    """
    with TemporaryDirectory() as root:
        rows = list(_run(Path(root)))
    methods = {}
    for name in _METHODS:
        results = [row["methods"][name] for row in rows]
        valid = sum(result["draft_valid"] for result in results)
        methods[name] = dict(
            valid=valid,
            invalid=len(rows) - valid,
            bytes=sum(result["bytes"] for result in results),
            **{key: sum(r["outcome"] == key for r in results) for key in _OUTCOMES},
        )
    report = dict(
        cases=len(rows),
        available=sum(row["expected"] is not None for row in rows),
        scalar_bytes=sum(row["scalar_bytes"] for row in rows),
        methods=methods,
    )
    if details:
        report["details"] = rows
    return report
