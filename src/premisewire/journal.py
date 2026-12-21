"""Receiver-bound history pins and incremental publication records.

The host authenticates the latest pin separately. The packet carries only
a starting pin and the rows needed to reach the requested publication.
"""

import re
from collections.abc import Iterable
from copy import copy, deepcopy
from dataclasses import dataclass

from .binary import _pack_log, _parse_rows, _read_row, _Reader, _write_row
from .model import Event, Policy, WireError
from .protocol import MAX_EVENTS, MAX_PACKET, NAME, _hash, _Log, canonical, decode
from .visibility import _groups, trace_visibility

_FULL = b"PWJ1"
_CACHED = b"PWC1"
_LAST = 0x80
_GAP = 0x40
_RESERVED = 0x20
_INDEX = 0x1F


@dataclass(frozen=True, slots=True)
class _Group:
    kind: str
    events: tuple[Event, ...]
    pin: str

    def boundary(self):
        return dict(kind=self.kind, events=[event.id for event in self.events])


def _close(prior, kind, events, log):
    ids = [e.id for e in events]
    return _Group(kind, tuple(events), _hash([prior, kind, ids, log.digest()]))


def _check_pin(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value):
        raise WireError("expected a journal pin")


def _fork(log: _Log) -> _Log:
    """Isolate mutable writer state while sharing immutable events and the pinned policy."""
    # The journal owns a checked, private copy of the policy. Reuse its ID.
    trial = copy(log)
    trial.by_id = log.by_id.copy()
    trial.tips = {name: chain.copy() for name, chain in log.tips.items()}
    trial.retired = log.retired.copy()
    return trial


def _rows(policy, groups, cached=False):
    writers = {name: i for i, name in enumerate(sorted(policy.sources))}
    codes = {}
    for group in groups:
        chunk = bytearray()
        for i, event in enumerate(group.events):
            control = writers[event.agent]
            if i == len(group.events) - 1:
                control |= _LAST
                if group.kind == "gap":
                    control |= _GAP
            chunk.append(control)
            if not cached:
                if event.agent not in codes:
                    names = sorted(policy.sources[event.agent])
                    codes[event.agent] = {name: i for i, name in enumerate(names)}
                _write_row(chunk, event, codes[event.agent])
        yield bytes(chunk)


def _extend(log, reader, cache, pin):
    writers = sorted(log.policy.sources)
    atoms = {writer: sorted(log.policy.sources[writer]) for writer in writers}
    group = []
    previous = -1
    while reader.offset < len(reader.data):
        control = reader.take(1)[0]
        index = control & _INDEX
        if (
            index >= len(writers)
            or index < previous
            or control & _RESERVED
            or (control & _GAP and not control & _LAST)
        ):
            raise WireError("invalid journal control or writer order")
        writer = writers[index]
        seq = len(log.tips.get(writer, ())) + 1
        if cache is None:
            event = log.issue(writer, *_read_row(reader, writer, seq, atoms[writer]))
        else:
            row = cache.get(f"{writer}:{seq}")
            if row is None:
                raise WireError("missing journal event in cache")
            if isinstance(row, Event):
                event = row
                log.append(event)
            else:
                # A PWB1 claim inherits its previous tip from this checked
                # writer. Issue and validate it once, at the receiving save.
                event = log.issue(writer, *row)
        group.append(event)
        previous = index
        if control & _LAST:
            cut = _close(pin, "gap" if control & _GAP else "commit", group, log)
            yield cut
            pin = cut.pin
            group = []
            previous = -1
    if group:
        raise WireError("incomplete journal group")


class Journal:
    """One receiver's checked publication history. Applying updates never mutates it."""

    __slots__ = ("_log", "_receiver", "_root", "_steps")

    def __init__(
        self,
        policy: Policy,
        receiver: str,
        events: Iterable[Event] = (),
        *,
        boundaries: list[dict] | None = None,
    ):
        if not isinstance(receiver, str) or not NAME.fullmatch(receiver):
            raise WireError("expected a receiver name")
        if (
            not isinstance(policy, Policy)
            or not isinstance(events, Iterable)
            or isinstance(events, (str, bytes, dict))
        ):
            raise WireError("expected a policy and event history")
        self._receiver = receiver
        self._log = _Log(deepcopy(policy))
        self._root = _hash(["premisewire/journal/1", receiver, self._log.digest()])
        full = _Log(self._log.policy, events)
        cuts = []
        pin = self._root
        for kind, group in _groups(self._log, full, [] if boundaries is None else boundaries):
            for event in group:
                self._log.append(event)
            cut = _close(pin, kind, group, self._log)
            cuts.append(cut)
            pin = cut.pin
        self._steps = tuple(cuts)

    @property
    def receiver(self) -> str:
        return self._receiver

    @property
    def events(self) -> tuple[Event, ...]:
        return tuple(self._log.by_id.values())

    @property
    def boundaries(self) -> list[dict]:
        return [step.boundary() for step in self._steps]

    @property
    def snapshot(self) -> str:
        return self._log.digest()

    @property
    def pin(self) -> str:
        return self._steps[-1].pin if self._steps else self._root

    @property
    def pins(self) -> tuple[str, ...]:
        return (self._root, *(step.pin for step in self._steps))

    def _position(self, pin):
        if pin is None:
            return 0
        _check_pin(pin)
        if pin == self._root:
            return 0
        # A retry usually covers the most recent save. Avoid materializing
        # every earlier pin just to locate a short suffix.
        for i in range(len(self._steps) - 1, -1, -1):
            if self._steps[i].pin == pin:
                return i + 1
        raise WireError("unknown receiver history pin")

    def visibility(self, goal: str, *, since: str | None = None) -> dict:
        """Replay publication decisions after a known journal pin."""
        index = self._position(since)
        start = tuple(e for step in self._steps[:index] for e in step.events)
        policy = self._log.policy
        return trace_visibility(
            (policy, start),
            (policy, self.events),
            goal,
            boundaries=[s.boundary() for s in self._steps[index:]],
        )

    def update(self, since: str | None = None, *, cached: bool = False) -> bytes:
        """Encode new groups. In cached mode the reviewer supplies the closing event log."""
        if type(cached) is not bool:
            raise WireError("expected a Boolean cache choice")
        start = self._position(since)
        base = self._root if since is None else since
        header = (_CACHED if cached else _FULL) + bytes.fromhex(base)
        return header + b"".join(_rows(self._log.policy, self._steps[start:], cached))

    def apply(self, data: bytes, *, target: str, cache: "JournalCache | None" = None) -> "Journal":
        """Check a complete transition against an independently trusted target pin.

        A cached frame needs the exact closing events. A local Journal can
        supply its checked writer histories without supplying the save order.
        """
        _check_pin(target)
        if not isinstance(data, bytes) or not 36 <= len(data) <= MAX_PACKET:
            raise WireError("expected a journal update of 36 bytes to 8 MiB")
        reader = _Reader(data)
        magic = reader.take(4)
        if magic not in (_FULL, _CACHED) or (magic == _CACHED) != (cache is not None):
            raise WireError("expected PWJ1 alone or PWC1 with the exact closing event cache")
        base = reader.take(32).hex()
        if base != self.pin and target != self.pin:
            raise WireError("journal update does not start at the saved pin")
        trusted = None
        if cache is not None:
            if type(cache) is Journal:
                # The source owns its checked log. Use the writer index only.
                # Its receiver, pin and publication boundaries do not transfer.
                trusted = cache._log
                if trusted.pid != self._log.pid:
                    raise WireError("event cache belongs to a different policy")
            else:
                if not isinstance(cache, (tuple, list)) or len(cache) > MAX_EVENTS:
                    raise WireError("expected a bounded event cache")
                trusted = _Log(self._log.policy, cache)
            trusted.check_prefix(self._log.cursor())

        # The receiver may have committed while its acknowledgment was lost.
        # A matching target alone never excuses a malformed or stale delivery.
        if target == self.pin:
            if self.update(base, cached=trusted is not None) != data:
                raise WireError("retry does not match the saved journal")
            result = self
        else:
            result = self._advance(reader, target, None if trusted is None else trusted.by_id)
        if trusted is not None and result.snapshot != trusted.digest():
            raise WireError("cache contains a different closing history")
        return result

    def _advance(self, reader, target, rows):
        result = copy(self)
        result._log = _fork(self._log)
        result._steps = self._steps + tuple(_extend(result._log, reader, rows, self.pin))
        if result.pin != target:
            raise WireError("journal update does not match the trusted target")
        return result

    def _advances(self, prior, local):
        if type(local) is not Journal or self._log.pid != local._log.pid:
            raise WireError("expected a checked journal under the same policy")
        ahead = {}
        total = sum(tip[0] for tip in prior.values())
        for writer, chain in local._log.tips.items():
            n = prior[writer][0] if writer in prior else 0
            # A shorter competing prefix is still a fork, even if unused.
            common = min(n, len(chain))
            if common and self._log.tips[writer][common - 1] != chain[common - 1]:
                raise WireError("competing local writer history")
            if len(chain) > n:
                total += len(chain) - n
                ahead[writer] = [len(chain), chain[-1]]
        if total > MAX_EVENTS:
            raise WireError("combined history exceeds journal limit")
        return ahead

    def inventory(self, local: "Journal") -> bytes:
        """Describe checked writer tips extending this opening. Authorize disclosure first."""
        return canonical(self._advances(self._log.cursor(), local)).encode()

    def _suffix(self, base):
        if self._log.cursor() == base:
            return b""
        return _pack_log(self._log, base)

    def supply(self, opening: "Journal", request: bytes) -> tuple[bytes, bytes]:
        """Send PWC1 and optional PWB1 from a known receiver opening and cursor JSON."""
        if type(opening) is not Journal or self._log.pid != opening._log.pid:
            raise WireError("expected a checked opening under the same policy")
        if not isinstance(request, bytes) or len(request) > 8192:
            raise WireError("expected a bounded inventory")
        ahead = decode(request)
        self._log.check_prefix(ahead)
        base = opening._log.cursor()
        if canonical(ahead).encode() != request or any(
            w in base and tip[0] <= base[w][0] for w, tip in ahead.items()
        ):
            raise WireError("expected canonical advancing writer tips")
        return self.update(opening.pin, cached=True), self._suffix(base | ahead)

    def _cursor_at(self, pin):
        if pin == self.pin:
            return self._log.cursor()
        # A lost reply can refer to an earlier opening. Walk back only the
        # intervening groups and recover the original tips from checked chains.
        index = self._position(pin)
        counts = {w: len(chain) for w, chain in self._log.tips.items()}
        for step in self._steps[index:]:
            for event in step.events:
                counts[event.agent] -= 1
        return {w: [n, self._log.tips[w][n - 1]] for w, n in counts.items() if n}

    def apply_partial(
        self, frame: bytes, *, local: "Journal", suffix: bytes, target: str
    ) -> "Journal":
        """Check a cached publication and any missing records as one immutable update.

        Retain the original opening, local snapshot and trusted target for a retry.
        The inventory conveys neither access rights nor publication boundaries.
        """
        _check_pin(target)
        if (
            not isinstance(frame, bytes)
            or not 36 <= len(frame) <= 36 + MAX_EVENTS
            or not frame.startswith(_CACHED)
            or not isinstance(suffix, bytes)
            or len(suffix) > MAX_PACKET
        ):
            raise WireError("expected a cached journal frame and optional binary suffix")
        reader = _Reader(frame)
        reader.take(4)
        pin = reader.take(32).hex()
        if pin != self.pin and target != self.pin:
            raise WireError("partial update does not start at the saved pin")
        prior = self._cursor_at(pin)
        ahead = self._advances(prior, local)
        base = prior | ahead
        if self.pin == target:
            if self.update(pin, cached=True) != frame or self._suffix(base) != suffix:
                raise WireError("partial retry does not match the saved journal")
            return self

        # Build an index containing just the advances. Each control consumes
        # one distinct next sequence number. No sender grouping is adopted.
        rows = {}
        for writer, (end, _) in ahead.items():
            start = prior[writer][0] if writer in prior else 0
            for seq in range(start + 1, end + 1):
                key = f"{writer}:{seq}"
                rows[key] = local._log.by_id[key]
        if suffix:
            supplied, checksum, extra = _parse_rows(self._log.policy, suffix, self._log.pid)
            if supplied != base or not extra:
                raise WireError("expected exactly the missing writer records")
            for writer, seq, claim in extra:
                rows[f"{writer}:{seq}"] = claim
        if len(rows) != len(frame) - 36:
            raise WireError("partial delivery does not cover the new events")
        result = self._advance(reader, target, rows)
        if suffix and result.snapshot != checksum:
            raise WireError("binary evidence digest mismatch")
        return result


JournalCache = Journal | tuple[Event, ...] | list[Event]
