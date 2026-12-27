"""Atomic local intake for independent correction deliveries."""

from dataclasses import KW_ONLY, dataclass, field

from .correction_outbox import CorrectionDelivery, CorrectionOutbox, _check, _key
from .model import WireError


@dataclass(frozen=True, slots=True)
class OutboxEntry:
    """A host-bound submission. Batch operations validate the packet and identifiers."""

    packet: bytes = field(repr=False)
    _: KW_ONLY
    caller: str
    action: str


_Group = list[OutboxEntry] | tuple[OutboxEntry, ...]


def _rows(box, entries):
    if type(box) is not CorrectionOutbox:
        raise WireError("expected a correction outbox")
    if type(entries) not in (list, tuple):
        raise WireError("expected a list or tuple of outbox entries")
    # Bound the snapshot even if the host changes its list during the call.
    batch = entries[:65]
    if not 1 <= len(batch) <= min(64, box._capacity):
        raise WireError("expected 1 to 64 entries within the outbox capacity")
    rows = {}
    for entry in batch:
        if type(entry) is not OutboxEntry:
            raise WireError("expected an outbox entry")
        key = _key(entry.caller, entry.action)
        if key in rows:
            raise WireError("repeated caller and action")
        packet = entry.packet
        _check(packet)
        rows[key] = packet
    return rows


def enqueue_corrections(box: CorrectionOutbox, entries: _Group) -> bool:
    """Save the entire group in order, or return False for insufficient free space.

    Invalid or already retained actions raise WireError even when full. Authorization
    and confirmation remain independent for every action when the host pumps the box.
    """
    rows = _rows(box, entries)
    with box._access() as db, db:
        for key in rows:
            if db.execute("SELECT 1 FROM outbox WHERE caller=? AND action=?", key).fetchone():
                raise WireError("delivery already retained")
        if db.execute("SELECT count(*) FROM outbox").fetchone()[0] + len(rows) > box._capacity:
            return False
        cursor = db.executemany(
            "INSERT INTO outbox(caller,action,packet,status) VALUES(?,?,?,'ready')",
            ((*key, packet) for key, packet in rows.items()),
        )
        if cursor.rowcount != len(rows):
            raise WireError("incomplete outbox insertion")
    return True


def retained_corrections(
    box: CorrectionOutbox, entries: _Group
) -> tuple[CorrectionDelivery, ...] | None:
    """Inspect exact saved packets without changing their states or releasing any bytes.

    Return states in request order or None if all are absent. Partial matches and
    changed packets raise WireError. Absence says nothing about past delivery.
    """
    rows = _rows(box, entries)
    found = []
    with box._access() as db:
        for key, packet in rows.items():
            row = db.execute(
                "SELECT packet,status FROM outbox WHERE caller=? AND action=?", key
            ).fetchone()
            if row is None:
                continue
            if row[0] != packet:
                raise WireError("delivery differs from the retained submission")
            state = "pending" if key in box._tickets else row[1]
            found.append(CorrectionDelivery(*key, state))
    if found and len(found) != len(rows):
        raise WireError("only part of the group is retained")
    return tuple(found) if found else None
