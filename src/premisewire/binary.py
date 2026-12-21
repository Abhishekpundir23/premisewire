"""PWB1 compact transport. Sender and receiver share a pinned policy.

Atom numbers are local to a writer. Per-writer sequence numbers and previous
hashes follow from the checkpoint and preceding rows. Incoming bytes always
go through the same semantic validation as JSON before a merge.
"""

from collections.abc import Iterable
from dataclasses import asdict
from struct import Struct

from .model import Event, Policy, WireError
from .protocol import MAX_EVENTS, MAX_PACKET, VERSION, _hash, _Log, policy_id

MAGIC = b"PWB1"
_HEADER = Struct(">4s32s32sB")
_GROUP = Struct(">BH")
_COUNT = Struct(">H")
_ROW = Struct(">HH")
_RETRACT = 0x8000
_NEGATIVE = 0x80


def pack(policy: Policy, events: Iterable[Event], since: dict | None = None) -> bytes:
    """Encode a full history or a suffix from a verified common checkpoint."""
    return _pack_log(_Log(policy, events), {} if since is None else since)


def _write_row(buffer: bytearray, event: Event, numbers: dict[str, int]) -> None:
    if event.kind == "retract":
        code = _RETRACT | int(event.value.partition(":")[2])
    else:
        code = numbers[event.value.removeprefix("!")]
        if event.value.startswith("!"):
            code |= _NEGATIVE
    evidence = event.evidence.encode("utf-8")
    buffer.extend(_ROW.pack(code, len(evidence)))
    buffer.extend(evidence)


def _pack_log(log: _Log, base: dict) -> bytes:
    """Encode an already checked history held inside a transaction."""
    policy = log.policy
    log.check_prefix(base)
    buffer = bytearray(
        _HEADER.pack(MAGIC, bytes.fromhex(log.pid), bytes.fromhex(log.digest()), len(log.tips))
    )
    for index, writer in enumerate(sorted(policy.sources)):
        if writer not in log.tips:
            continue
        start = base[writer][0] if writer in base else 0
        buffer.extend(_GROUP.pack(index, start))
        if start:
            buffer.extend(bytes.fromhex(base[writer][1]))
        end = len(log.tips[writer])
        buffer.extend(_COUNT.pack(end - start))
        numbers = {atom: i for i, atom in enumerate(sorted(policy.sources[writer]))}
        for seq in range(start + 1, end + 1):
            _write_row(buffer, log.by_id[f"{writer}:{seq}"], numbers)
    return bytes(buffer)


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.offset = 0

    def take(self, length: int) -> bytes:
        end = self.offset + length
        if end > len(self.data):
            raise WireError(f"truncated PWB1 message at byte {self.offset}")
        part = self.data[self.offset : end]
        self.offset = end
        return part

    def read(self, layout: Struct) -> tuple:
        return layout.unpack(self.take(layout.size))


def _literal(code: int, writer: str, seq: int, atoms: list[str]) -> tuple[str, str]:
    if code & _RETRACT:
        target = code ^ _RETRACT
        if not 0 < target < seq:
            raise WireError("invalid PWB1 retraction target")
        return "retract", f"{writer}:{target}"
    number = code & ~_NEGATIVE
    if number >= len(atoms):
        raise WireError("invalid PWB1 atom index or reserved bits")
    return "assert", ("!" if code & _NEGATIVE else "") + atoms[number]


def _read_row(reader: _Reader, writer: str, seq: int, atoms: list[str]) -> tuple[str, str, str]:
    code, length = reader.read(_ROW)
    kind, value = _literal(code, writer, seq, atoms)
    if not 1 <= length <= 2048:
        raise WireError("invalid PWB1 evidence length")
    try:
        evidence = reader.take(length).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WireError("invalid UTF-8 evidence in PWB1 packet") from exc
    return kind, value, evidence


def _parse_rows(policy: Policy, data: bytes, expected: str):
    """Parse bounded, ordered claims. The caller must validate chains and digest."""
    if len(data) > MAX_PACKET:
        raise WireError("PWB1 packet exceeds 8 MiB")
    reader = _Reader(data)
    magic, pid, checksum, groups = reader.read(_HEADER)
    if magic != MAGIC or pid.hex() != expected:
        raise WireError("different protocol or policy")
    agents = sorted(policy.sources)
    if groups > len(agents):
        raise WireError("too many PWB1 groups")
    rows = []
    base = {}
    last = -1
    total = 0
    for _ in range(groups):
        index, start = reader.read(_GROUP)
        if not last < index < len(agents):
            raise WireError("unknown or out-of-order PWB1 writer")
        last = index
        writer = agents[index]
        atoms = sorted(policy.sources[writer])
        if start:
            base[writer] = [start, reader.take(32).hex()]
        (count,) = reader.read(_COUNT)
        total += start + count
        if not start + count or total > MAX_EVENTS:
            raise WireError("invalid PWB1 stream length")
        for seq in range(start + 1, start + count + 1):
            rows.append((writer, seq, _read_row(reader, writer, seq, atoms)))
    if reader.offset != len(data):
        raise WireError("trailing bytes after PWB1 packet")
    return base, checksum.hex(), rows


def _decode(policy: Policy, data: bytes) -> dict:
    """Reconstruct a packet. Only load_packet can validate against the local prefix."""
    pid = policy_id(policy)
    base, checksum, claims = _parse_rows(policy, data, pid)
    tips = {writer: tip for writer, (_, tip) in base.items()}
    rows = []
    for writer, seq, claim in claims:
        row = asdict(Event(writer, seq, *claim, tips.get(writer, pid)))
        rows.append(row)
        tips[writer] = _hash(row)
    return {"format": VERSION, "policy": pid, "digest": checksum, "base": base, "events": rows}
