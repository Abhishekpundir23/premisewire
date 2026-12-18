"""Matched historical windows and real MCP responses for a single permitted field."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import canonical
from premisewire.mcp import _Server
from premisewire.observer import RunObserver, build_feed
from premisewire.protocol import decode
from premisewire.review_desk import ReviewDesk
from premisewire.review_tool import _ReviewTool
from premisewire.tracked import TrackedTurnStore

from ..recheck import _observation
from ..review_cause import _jobs, _reference
from ..review_updates import _checkpoint, _note, _samples

# One run per row. Each P or F is a new attempt. A dash is missing evidence.
# Columns after history: first status visit, (second status opening, visit),
# (receipt opening, baseline, visit). A zero visit means no confirmed display.
_RUNS = (
    ("PPFPPPPP", 0, (1, 4), (1, 1, 0)),
    ("FFPFFPPP", 2, (6, 0), (1, 1, 3)),
    ("PFPPP-PP", 0, (1, 4), (2, 2, 0)),
    ("FPP-FPFP", 0, (1, 4), (5, 1, 0)),
    ("PPFPPFPP", 0, (1, 7), (4, 4, 0)),
    ("FFPPFFFF", 0, (5, 0), (1, 1, 4)),
    ("PPPF-PPP", 2, (1, 4), (6, 1, 0)),
    ("FPPF-FPP", 0, (1, 5), (2, 2, 0)),
    ("PFPPFFPP", 3, (1, 7), (3, 1, 0)),
    ("FFFPFPPP", 2, (6, 0), (3, 3, 0)),
    ("FPPPF-FF", 3, (1, 5), (2, 2, 0)),
    ("PFFPP-PP", 2, (1, 6), (1, 1, 7)),
    ("FPPFFPPP", 3, (1, 6), (1, 1, 0)),
    ("PFPFPPFF", 4, (7, 0), (1, 1, 4)),
    ("PPFFPPF-", 0, (1, 7), (5, 5, 0)),
    ("FFPPF-FF", 0, (1, 6), (7, 1, 0)),
)


@dataclass(frozen=True)
class Case:
    key: str
    run: str
    split: str
    select: str
    tool: dict
    timeline: dict
    expected: dict


def _timeline(facts, note):
    """Project only the selected observations and the issue state at the start."""
    key, seen = note["id"], note["seen"]
    if note["grant"] == "none":
        return dict(id=key, allowed=False, previously_allowed=seen is not None)
    opening = note["opening"]["revision"]
    start = seen["revision"] if seen else opening
    base = next(s for s in facts if s and s["fingerprint"] == note["baseline"])
    field = "status" if note["select"] == "status" else "receipt_current"
    values = [
        _observation(base, sample)[field] if sample else None for sample in facts[opening - 1 :]
    ]
    prior = values[: start - opening + 1]
    return dict(
        id=key,
        prior_issue=any(v != prior[0] for v in prior),
        observations=[
            dict(revision=i, **{field: value})
            for i, value in enumerate(values[start - opening :], start)
        ],
    )


def _lookup(server, key):
    request = dict(
        jsonrpc="2.0",
        id=1,
        method="tools/call",
        params=dict(
            name="get_review_cause",
            arguments=dict(id=key),
            _meta={
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientCapabilities": {},
            },
        ),
    )
    result = server.handle(request)["result"]
    if result["isError"] or decode(result["content"][0]["text"]) != result["structuredContent"]:
        raise ValueError("unexpected review tool response")
    return result["structuredContent"]


def _run(root, number, states, first, second, receipt):
    run = f"run-{number:02d}"
    split = "development" if number <= 4 else "heldout"
    samples = _samples(7541000 + number, states)
    facts = [dict(_jobs(s), fingerprint=s["fingerprint"]) if s else None for s in samples]
    db = root / "desk.db"
    TrackedTurnStore.create(db)
    desk = ReviewDesk(db)

    def publish(stop):
        feed = build_feed(case_id=run, samples=samples[:stop])
        host = dict(case_id=run, expected=feed["digest"])
        RunObserver(db).apply(feed, **host)
        return feed, host

    def entry(index, select, opening, visit, baseline=1):
        key = "n" + sha256(f"retelling/{run}/{index}".encode()).hexdigest()[:8]
        note = _note(run, samples, key, select, opening, baseline)
        note.update(version=1, grant=select)
        return note, visit

    opened, base, shown = receipt
    schedule = [
        entry(0, "status", 1, first),
        entry(1, "status", *second),
        entry(2, "receipt", opened, shown, base),
        entry(3, "status" if number % 2 else "receipt", 1, 2 if number % 4 in (0, 3) else 0),
    ]
    seen = {}
    for visit in sorted({v for _, v in schedule if v}):
        prior, host = publish(visit)
        notes = [note for note, v in schedule if v == visit]
        rows = desk.prepare(prior, **host, reviewer="mira", notes=notes)
        desk.confirm(
            case_id=run, reviewer="mira", shown=[dict(id=r["id"], ticket=r["ticket"]) for r in rows]
        )
        for note in notes:
            seen[note["id"]] = _checkpoint(note, visit, host["expected"])

    feed, host = publish(len(samples))
    notes = [note for note, _ in schedule]
    notes[-1].update(grant="none", version=2 if schedule[-1][1] else 1)
    rows = desk.prepare(feed, **host, reviewer="mira", notes=notes)
    pending = [dict(reviewer="mira", id=r["id"], ticket=r["ticket"]) for r in rows]
    packets = desk.explain_pending_reviews(feed, **host, pending=pending)
    files = dict(feed=feed, pending=pending, packets=packets)
    for name, data in files.items():
        (root / name).write_text(canonical(data))
    server = _Server(
        _ReviewTool(database=db, reviewer="mira", **host, **{name: root / name for name in files})
    )
    for record in notes:
        key = record["id"]
        note = dict(record, seen=seen.get(key))
        attention, cause = _reference(facts, note)
        expected = dict(id=key, attention=attention, cause=cause)
        tool = _lookup(server, key)
        if canonical(tool) != canonical(expected):
            raise ValueError("MCP and job reference disagree")
        yield Case(key, run, split, note["select"], tool, _timeline(facts, note), expected)


def cases() -> tuple[Case, ...]:
    result = []
    for number, row in enumerate(_RUNS, 1):
        with TemporaryDirectory() as tmp:
            result.extend(_run(Path(tmp), number, *row))
    return tuple(result)
