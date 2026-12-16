"""One clarification turn before a separately confirmed release read."""

from collections.abc import Callable
from threading import Lock

from .challenge import _pin
from .model import WireError
from .protocol import NAME, _hash, canonical, decode
from .scope import GRANTS, SELECTIONS, _reader, scope_request
from .scope_confirm import resolve_confirmed_scope

MAX_MESSAGE = 512
MODES = ("direct", "focused")
STATES = ("active", "cancelled", "unsupported", "replaced", "skipped")
ANCHORS = ("status", "receipt")
FOCUSED = ("keep", "add", "switch", "clarify")


def _question(case_id, baseline, observed, turn, anchor, mode):
    if type(turn) is not str or not NAME.fullmatch(turn):
        raise WireError("expected a lowercase turn ID")
    if type(anchor) is not str or anchor not in ANCHORS:
        raise WireError("expected one initial field")
    if type(mode) is not str or mode not in MODES:
        raise WireError("expected direct or focused clarification")
    scope_request(case_id, baseline, anchor)
    return dict(
        format="premisewire/clarify/1",
        case=case_id,
        baseline=baseline,
        observed=_pin(observed),
        turn=turn,
        anchor=anchor,
        mode=mode,
    )


def _read(value):
    if type(value) is dict:
        try:
            value = canonical(value)
        except (TypeError, ValueError, RecursionError) as exc:
            raise WireError("invalid clarification message") from exc
    if type(value) not in (str, bytes) or len(value) > MAX_MESSAGE:
        raise WireError("expected a clarification message up to 512 bytes")
    try:
        data = value.encode() if isinstance(value, str) else value
    except UnicodeError as exc:
        raise WireError("invalid clarification text") from exc
    if len(data) > MAX_MESSAGE:
        raise WireError("clarification message too large")
    obj = decode(data)
    if not isinstance(obj, dict) or data.removesuffix(b"\n") != canonical(obj).encode():
        raise WireError("expected canonical clarification JSON")
    return obj


def _reply(question, choice):
    choices = SELECTIONS if question["mode"] == "direct" else FOCUSED
    if type(choice) is not str or choice not in choices:
        raise WireError("choice does not belong to this question")
    return dict(format="premisewire/clarify-reply/1", question=_hash(question), choice=choice)


def clarification_reply(question: dict | str | bytes, choice: str) -> dict:
    """Bind one choice to the exact question received from the host."""
    q = _read(question)
    expected = _question(
        *(q.get(k) for k in ("case", "baseline", "observed", "turn", "anchor", "mode"))
    )
    if q != expected:
        raise WireError("wrong clarification question schema")
    return _reply(expected, choice)


def _selection(question, choice):
    if question["mode"] == "direct":
        return choice
    anchor = question["anchor"]
    other = "receipt" if anchor == "status" else "status"
    return {"keep": anchor, "add": "both", "switch": other, "clarify": "clarify"}[choice]


class Clarification:
    """One in-process handle. The host owns turn uniqueness and session binding."""

    __slots__ = ("_question", "_used")

    def __init__(
        self, *, case_id: str, baseline: str, observed: str, turn: str, anchor: str, mode: str
    ):
        self._question = _question(case_id, baseline, observed, turn, anchor, mode)
        self._used = Lock()

    @property
    def question(self) -> dict:
        return self._question.copy()

    def finish(
        self,
        wire: dict | str | bytes | None,
        *,
        state: str,
        confirmed: str,
        grant: str,
        load: Callable[[], tuple[dict, dict]] | None = None,
        latest: Callable[[], str | None] | None = None,
    ) -> dict:
        """Consume even on invalid input or an exception. Never reopen this turn."""
        # A nonblocking claim also excludes concurrent and re-entrant callbacks.
        if not self._used.acquire(blocking=False):
            raise WireError("clarification turn already consumed")
        if type(state) is not str or state not in STATES:
            raise WireError("invalid host turn state")
        if type(grant) is not str or grant not in GRANTS:
            raise WireError("expected an explicit host grant")
        if type(confirmed) is not str or confirmed not in SELECTIONS:
            raise WireError("expected an independent selection")
        if state != "active":
            return dict(outcome=state, answer=None)
        reply = _read(wire)
        q = self._question
        if reply != _reply(q, reply.get("choice")):
            raise WireError("reply does not match this clarification turn")
        selected = _selection(q, reply["choice"])
        if selected == "clarify" or selected != confirmed:
            return dict(outcome="clarify" if selected == "clarify" else "mismatch", answer=None)
        if not _reader(latest):
            raise WireError("expected a synchronous freshness reader")
        head = None

        def observe():
            nonlocal head
            head = latest()
            return head

        result = resolve_confirmed_scope(
            scope_request(q["case"], q["baseline"], selected),
            case_id=q["case"],
            baseline=q["baseline"],
            confirmed=confirmed,
            grant=grant,
            load=load,
            latest=observe,
        )
        # The scope resolver checked the loaded pair against the final head.
        # Also withhold a newer pair that already changed while waiting for the reply.
        if result["outcome"] == "answered" and head != q["observed"]:
            return dict(outcome="superseded", answer=None)
        return dict(outcome=result["outcome"], answer=result["answer"])
