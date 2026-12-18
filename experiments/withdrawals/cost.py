"""Local cost of checking for sparse and widespread withdrawals."""

import json
import platform
import sqlite3
from contextlib import closing
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from examples.review_tool_demo import _change
from premisewire.protocol import decode
from premisewire.review_exchange import withdraw_exchange_offer

from . import _inputs, _queue, _require, _route, _setup

# Give the same conventional outbox a set-based alternative to a Python
# loop. Each app row contains one nonempty ticket set for one fixed route.
_DUE = """
SELECT o.* FROM app_offers o
WHERE o.sender=? AND o.done=0 AND EXISTS (
  SELECT 1 FROM json_each(o.tickets) t
  LEFT JOIN review_displays d
    ON d.case_id=json_extract(o.route,'$.case_id')
   AND d.reviewer=json_extract(o.route,'$.reviewer')
   AND d.note_id=json_extract(t.value,'$.id')
  LEFT JOIN observer_streams s ON s.case_id=d.case_id
  WHERE d.ticket IS NOT json_extract(t.value,'$.ticket')
     OR d.confirmed IS NOT 0 OR d.digest IS NOT o.expected OR s.digest IS NOT o.expected
) ORDER BY o.sequence
"""


def _sql_page(app):
    with closing(app._connect()) as db, db:
        db.execute("BEGIN")
        return [
            dict(
                **decode(row["route"]),
                sequence=row["sequence"],
                request=row["request"],
                notice=withdraw_exchange_offer(row["offer"]),
            )
            for row in db.execute(_DUE, (app.sender,))
        ]


def _measure(readers, expected, repeats):
    samples = {key: [] for key in readers}
    order = list(readers)
    for index in range(repeats + 1):
        for name in order:
            start = perf_counter_ns()
            rows = readers[name]()
            elapsed = perf_counter_ns() - start
            actual = [{k: v for k, v in row.items() if k != "sequence"} for row in rows]
            _require(actual == expected, "changed withdrawal set")
            if index:  # Exclude the first warm-up poll.
                samples[name].append(elapsed)
        order.reverse()
    return {key: median(values) for key, values in samples.items()}


def _all_pages(queue):
    rows = []
    while True:
        page = queue.pending(after=rows[-1]["sequence"] if rows else 0)
        rows.extend(page)
        if len(page) < 100:
            return rows


def _trial(root, size, method, *, affected=4, repeats=11):
    host, notes = _setup(root)
    queue = _queue(method, root)
    expected = []
    issue = []
    for number in range(size):
        full = number % (size // affected) == 0
        inputs = _inputs(root, "pack" if full else "release")
        request = f"review-{number}"
        route = dict(_route("pack"), task=f"build-{number}")
        start = perf_counter_ns()
        offer = queue.issue(request, **route, **inputs)
        issue.append(perf_counter_ns() - start)
        if full:
            expected.append(
                dict(
                    **route, sender="build", request=request, notice=withdraw_exchange_offer(offer)
                )
            )
    _require(len(expected) == affected, "unexpected affected count")
    readers = {method: queue.pending}
    if method == "app":
        readers["sql"] = lambda: _sql_page(queue)
    else:
        readers[method] = lambda: _all_pages(queue)
    before = _measure(readers, [], repeats)
    start = perf_counter_ns()
    _change("revoke", host, notes)
    revoke = perf_counter_ns() - start
    after = _measure(readers, expected, repeats)
    return dict(
        size=size,
        affected=affected,
        method=method,
        issue_ns=median(issue),
        revoke_ns=revoke,
        idle_ns=before,
        ready_ns=after,
        file_bytes=host["database"].stat().st_size,
    )


def compare():
    trials = []
    order = ["app", "outbox"]
    for size, affected in ((8, 4), (128, 4), (512, 4), (512, 512)):
        for _ in range(5):
            for method in order:
                with TemporaryDirectory() as folder:
                    trials.append(_trial(Path(folder), size, method, affected=affected))
            order.reverse()
    return dict(
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
        machine=platform.machine(),
        system=platform.system(),
        trials=trials,
    )


if __name__ == "__main__":
    print(json.dumps(compare(), sort_keys=True))
