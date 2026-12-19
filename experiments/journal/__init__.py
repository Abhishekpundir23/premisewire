"""Compare journal updates, full retransmission and an already trusted application log."""

from collections import Counter
from hashlib import sha256

from ..changes.scenarios import CORPUS, cases
from ..visibility.reference import Reference
from .growth import growth
from .recovery import recover
from .schedules import measure


def study(*, details=False):
    fixtures = list(cases())
    counts = Counter()
    totals = Counter()
    rows = []
    for case in fixtures:
        rows.extend(measure(Reference(case), counts, totals))
    result = dict(
        corpus_sha256=sha256(CORPUS.read_bytes()).hexdigest(),
        cases=len(fixtures),
        counts=counts,
        bytes=totals,
        recovery=recover(fixtures),
        growth=growth(),
    )
    if details:
        result["rows"] = rows
    return result
