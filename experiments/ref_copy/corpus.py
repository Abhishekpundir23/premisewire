"""Disposable synthetic desks. The deterministic tickets here never leave a test desk."""

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from hashlib import sha256
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import canonical
from premisewire.observer import RunObserver, build_feed
from premisewire.review_desk import ReviewDesk
from premisewire.review_refs import resolve_review_refs, review_refs, review_values
from premisewire.tracked import TrackedTurnStore

from ..direction.corpus import _history
from ..recheck import _observation

FIELDS = ("status", "receipt_current")
_EDGES = [("failure", "success"), ("success", "failure")]
_EDGES.extend(permutations(("failure", "skipped", "success"), 2))


@dataclass(frozen=True)
class Case:
    block: int
    name: str
    split: str
    values: list[dict]
    refs: list[str]

    def slot(self, index):
        return dict(id=self.name, field=FIELDS[index])


@contextmanager
def desk(block):
    source, target = _EDGES[block]
    name = f"note-{block + 1:02d}"
    case = f"report-{block + 1:02d}"
    revision = block + 3
    samples = _history(7841000 + block, revision, source, target)
    observed = _observation(samples[-3], samples[-2])
    gold = [
        dict(id=name, field=field, revision=revision, after=observed[field], now="unverified")
        for field in FIELDS
    ]
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        db = root / "review.db"
        TrackedTurnStore.create(db)
        observer = RunObserver(db)
        reviews = ReviewDesk(db)
        prefix = build_feed(case_id=case, samples=samples[:-2])
        observer.apply(prefix, case_id=case, expected=prefix["digest"])
        opening = observer.head(case_id=case)
        feed = build_feed(case_id=case, samples=samples)
        host = dict(case_id=case, expected=feed["digest"])
        observer.apply(feed, **host)
        note = dict(
            id=name,
            instance="draft",
            version=1,
            opening=opening,
            baseline=opening["fingerprint"],
            select="both",
            grant="both",
            confirmed="both",
        )
        reviews.prepare(feed, **host, reviewer="mira", notes=[note])
        # Make the fixed benchmark byte-reproducible without touching the
        # application's entropy source or accepting an external store path.
        fixture = sha256(f"synthetic-ref-copy/{case}".encode()).hexdigest()
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("UPDATE review_displays SET ticket=? WHERE note_id=?", (fixture, name))
        pending = [dict(reviewer="mira", id=name, ticket=fixture)]
        packets = reviews.explain_pending_reviews(feed, pending=pending, **host)
        for key, obj in (("feed", feed), ("pending", pending), ("packets", packets)):
            file = root / (key + ".json")
            file.write_text(canonical(obj))
            host[key] = file
        host.update(reviewer="mira", database=db)
        slots = [dict(id=name, field=field) for field in FIELDS]
        refs = review_refs(slots, **host)
        for result in (
            review_values(slots, **host),
            resolve_review_refs(canonical(refs), slots, **host),
        ):
            if canonical(result) != canonical(gold):
                raise ValueError("host disagrees with required jobs")
        yield Case(block, name, "development" if block < 2 else "heldout", gold, refs), host


def cases():
    records = []
    for i in range(len(_EDGES)):
        with desk(i) as (record, _):
            records.append(record)
    return records
