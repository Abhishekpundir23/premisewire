"""Opt-in scheduling of host-declared independent correction conversations."""

import inspect
from collections.abc import Callable
from dataclasses import KW_ONLY, dataclass
from time import monotonic_ns

from .correction_outbox import CorrectionOutbox, CorrectionUpdate, _key
from .correction_receiver import CorrectionReceiver
from .model import WireError
from .protocol import decode


@dataclass(frozen=True, slots=True)
class CorrectionRoute:
    """Trusted local ordering metadata. A group spans all callers in this outbox."""

    conversation: str
    _: KW_ONLY
    group: str
    followup: bool = False


_Key = tuple[str, str]
_Route = Callable[[str, str], CorrectionRoute]


class CorrectionTurns:
    """Drive one fair sender. Use this pump exclusively, including after restart.

    The host supplies stable routes for every retained key, including held work.
    Unrelated conversations may pass an ordinary head at most 'limit' times
    before it advances. There is no wall-clock guarantee.
    """

    def __init__(self, box: CorrectionOutbox, route: _Route, *, limit: int = 0):
        if type(box) is not CorrectionOutbox or box._policy != "fair":
            raise WireError("expected a fair correction outbox")
        if type(limit) is not int or limit not in (0, 1, 2):
            raise WireError("expected a follow-up limit of 0, 1 or 2")
        if not callable(route) or any(
            check(fn)
            for fn in (route, route.__call__)
            for check in (
                inspect.iscoroutinefunction,
                inspect.isgeneratorfunction,
                inspect.isasyncgenfunction,
            )
        ):
            raise WireError("expected a synchronous route resolver")
        self._box = box
        self._route = route
        self._limit = limit
        self._bindings: dict[_Key, tuple[CorrectionRoute, bytes]] = {}
        # Treat existing heads as having spent their entire allowance. Repeated
        # restarts must never grant more turns in front of the same waiting head.
        heads = {}
        for item in box.items():
            heads.setdefault(item.caller, item.action)
        self._spent = {key: limit for key in heads.items()}

    def _binding(self, key, packet):
        try:
            route = self._route(*key)
            if inspect.iscoroutine(route):
                route.close()
        except Exception:
            raise WireError("missing correction route") from None
        if type(route) is not CorrectionRoute or type(route.followup) is not bool:
            raise WireError("expected a correction route")
        _key(route.conversation, route.group)
        previous = self._bindings.get(key)
        if previous is None:
            # The packet can contradict the trusted route, never grant priority.
            if decode(packet)["conversation"] != route.conversation:
                raise WireError("wrong conversation in correction route")
        elif previous != (route, packet):
            raise WireError("changed retained correction route")
        return route

    def _plan(self, completed):
        box = self._box
        confirmed = {(u.caller, u.action) for u in completed if u.status == "confirmed"}
        bindings, heads, later, retries = {}, {}, {}, {}
        groups, conversations, ready = set(), set(), set()
        for caller, action, status, packet in box._db.execute(
            "SELECT caller,action,status,packet FROM outbox ORDER BY id"
        ):
            key = (caller, action)
            route = self._binding(key, packet)
            bindings[key] = route, packet
            if key in confirmed:
                continue
            heads.setdefault(caller, key)
            if route.followup:
                later.setdefault(caller, key)
            if key in box._retry:
                retries[caller] = key
            # A denied, uncertain or in-flight predecessor remains a barrier.
            if (
                status == "ready"
                and route.group not in groups
                and route.conversation not in conversations
            ):
                ready.add(key)
            groups.add(route.group)
            conversations.add(route.conversation)

        self._bindings = bindings
        self._spent = {head: self._spent.get(head, 0) for head in heads.values()}
        # Keep the sender's rotating caller order and one live ticket per caller.
        for caller, _ in box._eligible(completed):
            head = heads[caller]
            if head not in ready:
                continue
            if caller in retries:
                retry = retries[caller]
                if retry in ready and monotonic_ns() >= box._retry[retry][1]:
                    yield retry
                continue
            candidate = later.get(caller, head)
            if candidate != head and candidate in ready and self._spent[head] < self._limit:
                # Count even a denied or busy attempt. A busy retry retains
                # the same turn and must still observe the sender's backoff.
                self._spent[head] += 1
                yield candidate
            else:
                yield head

    def pump(self, receiver: CorrectionReceiver) -> tuple[CorrectionUpdate, ...]:
        """Collect completed tickets and attempt at most one action per free caller."""
        if type(receiver) is not CorrectionReceiver:
            raise WireError("expected a correction receiver")
        box = self._box
        with box._access():
            completed = list(box._collect())
            updates = completed.copy()
            for key in self._plan(completed):
                updates.append(CorrectionUpdate(*key, box._send(key, receiver)))
            box._acknowledge(completed)
            for update in completed:
                if update.status == "confirmed":
                    del self._bindings[update.caller, update.action]
            return tuple(updates)
