"""Read one review through MCP. The host fixes the recipient, publication and queue."""

from pathlib import Path

from .challenge import _STATUSES
from .mcp import Json, _serve, _Server, _tool
from .model import WireError
from .observer import MAX_SAMPLES
from .protocol import MAX_PACKET, NAME, canonical, decode
from .recheck import MAX_REVIEWS, _name
from .review_cause import MAX_CAUSES, _verify_many
from .review_desk import ReviewDesk

_TOOL = "get_review_cause"
_UNAVAILABLE = "Review unavailable. Ask the host to refresh the review."


def _description() -> Json:
    # No reviewer, queue membership or private ticket in discovery.
    note = {"type": "string", "pattern": f"^{NAME.pattern}$"}
    tool = _tool(
        _TOOL,
        "Read one host-supplied note ID. New means fresh activity, open means an earlier "
        "issue remains, clear means no review is needed. A change is the first relevant "
        "transition since display or opening, never release permission. Ask the host on error.",
        id=note,
    )

    def closed(**fields):
        return dict(
            type="object", properties=fields, required=list(fields), additionalProperties=False
        )

    def pair(items):
        return dict(type="array", minItems=2, maxItems=2, items=items)

    revision = dict(type="integer", minimum=2, maximum=MAX_SAMPLES)
    fields = dict(
        type="object",
        minProperties=1,
        additionalProperties=False,
        properties=dict(
            status=pair(dict(type="string", enum=list(_STATUSES))),
            receipt_current=pair(dict(type="boolean")),
        ),
    )
    tool["outputSchema"] = closed(
        id=note,
        attention=dict(type="string", enum=["new", "open", "clear"]),
        cause=dict(
            anyOf=[
                dict(type="null"),
                closed(kind=dict(enum=["access", "withheld"])),
                closed(kind=dict(enum=["lost", "restored"]), revision=revision),
                closed(kind=dict(enum=["change"]), revision=revision, fields=fields),
            ]
        ),
    )
    return tool


def _read(path: Path, limit: int) -> bytes:
    if not path.is_file():
        raise WireError("expected a local review file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise WireError("review file too large")
    return data


class _ReviewQueue:
    """Pin the host's ticket list once. Each read rechecks the complete queue."""

    _canonical_pending = False

    def __init__(
        self,
        *,
        feed: str | Path,
        database: str | Path,
        pending: str | Path,
        packets: str | Path,
        case_id: str,
        expected: str,
        reviewer: str,
    ):
        if any(str(path) == "-" for path in (database, feed, pending, packets)):
            raise WireError("review data requires local files, stdin is reserved")
        _name(reviewer)
        raw = _read(Path(pending), 4096 * MAX_REVIEWS)
        records = decode(raw)
        if self._canonical_pending and raw.removesuffix(b"\n") != canonical(records).encode():
            raise WireError("expected a canonical pending array")
        if type(records) is not list or any(
            type(row) is not dict or row.get("reviewer") != reviewer for row in records
        ):
            raise WireError("expected pending tickets for one reviewer")
        self._desk = ReviewDesk(database)
        self._feed = Path(feed).absolute()
        self._packets = Path(packets).absolute()
        # Pin membership once. A replaced file must never choose a new set of notes.
        self._pending = records
        self._reviewer = reviewer
        self._host = dict(case_id=case_id, expected=expected)

    def _checked(self) -> list[dict]:
        def check(reviews):
            return _verify_many(
                _read(self._packets, MAX_CAUSES),
                lambda: _read(self._feed, MAX_PACKET),
                **self._host,
                reviews=reviews,
            )

        # The desk checks every current ticket before and after unlocked file reads.
        return self._desk._using_pending_many(check, **self._host, pending=self._pending)


class _ReviewTool(_ReviewQueue):
    def __init__(self, **host):
        super().__init__(**host)
        self._checked()
        self._index = {row["id"]: i for i, row in enumerate(self._pending)}
        self.tools = {_TOOL: _description()}

    def call(self, name: str, args: Json) -> Json:
        key = args.get("id")
        if name != _TOOL or args.keys() != {"id"} or type(key) is not str or key not in self._index:
            raise WireError(_UNAVAILABLE)
        try:
            row = self._checked()[self._index[key]]
        except (WireError, OSError):
            # Tool errors reach the model. Never forward a path, packet or database error.
            raise WireError(_UNAVAILABLE) from None
        return dict(id=key, attention=row["attention"], cause=row["cause"])


def serve_reviews(**host) -> None:
    """Validate private startup files before reading any protocol messages."""
    _serve(_Server(_ReviewTool(**host)))
