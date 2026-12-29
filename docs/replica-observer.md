# Follow a local publication across repeated checks

A dashboard can ask whether a previously corrected export still passes.
Rebuilding the entire source journal on every check gets expensive.
The Python observer holds one checked journal and asks SQLite whether
the source has changed. The host still checks access every time.

## Run the example

This [offline example](../examples/replica_observer_demo.py) uses
fictional reports and temporary local databases.

```sh
export PYTHONPATH=src
python3 -m examples.replica_observer_demo
```

```text
East export after correction    supported    2 access checks    0 fetches
Same publication    supported    2 access checks    0 fetches
After a missed Audit report    conflict    3 access checks    1 fetch
Reopened reader    conflict    2 access checks    0 fetches
Earlier answer rejected after access renewal    2 access checks
Same publication, new grant    conflict    2 access checks    0 fetches
```

Add `--scenario revoked` to withdraw permission before the last read.
The example exits with status 2 and withholds that answer. The example
reopens the receiving store while keeping the source observer open.

## Start with an independently trusted publication

The receiver's pin identifies a particular journal history, including
its commit boundaries. Obtain the current pin from a trusted publisher.
A stale opening pin causes refusal even if the source now extends it.
This small example uses a second local writer and an already authorized
reader to show the two operations in isolation.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw

policy = pw.Policy("exports", {"qa": ("east.pass",), "audit": ("east.pass",)}, ())
with TemporaryDirectory() as tmp:
    source = pw.Replica(Path(tmp) / "exports.db", policy)
    source.record("qa", "assert", "east.pass", "QA checked the final export.")
    opening = source.journal("desk")
    with pw.observe_replica(source, "desk", opening=opening.pin) as observer:
        assert observer.pin() == opening.pin
        publisher = pw.Replica(source.path, policy)
        publisher.record("audit", "assert", "!east.pass", "Audit found a missing tile.")
        target = observer.pin()
        frame = observer.fetch(opening.pin, target)
        assert frame == publisher.journal("desk").update(opening.pin)
```

For a [current correction answer](correction-answer.md), use these
operations in the host's existing callbacks.

1. On **every** `latest()` call, consult the live display grant for
   the user, receiver, goal and approved correction. If access has ended,
   decline. If the grant names a pin, require it to match `observer.pin()`.
   Return the exact scoped grant with the checked pin and current display
   generation. Renewals need a new generation even at an unchanged pin.
2. Separately authorize retrieval and storage of the **whole journal**.
   Its suffix can contain unrelated evidence. Only then pass
   `observer.fetch` to `refresh_correction_answer`, or check that
   permission inside a fetch wrapper when access can change.
3. Withhold the answer on `WireError`. A publisher can advance between
   the pin check and the fetch. Read the live grant again before retrying.
   After a storage failure, reopen with a fresh trusted anchor. Never
   substitute a cached verdict for a failed check.

## Operating limits

Use one context per reader on its opening thread and process. Keep
the source on a stable local path, updated through SQLite. Leave the
private connection alone. Coordinate replacement, restoration and
migration by closing observers first. The source and publisher must be
trusted. This API offers a point-in-time check, with no guarantee that
the result stays current after it returns.

The observer samples [SQLite data_version](https://www.sqlite.org/pragma.html#pragma_data_version)
twice on the same read-only connection, outside any retained transaction.
It compares only values from that connection. A changed version triggers
a checked reconstruction in a short transaction, even for unrelated
writes. The old pin must still occur in the reconstructed history.
A change detected during the read or suffix generation causes refusal.
No transaction spans the caller's work. In WAL mode follow SQLite's
[read-only access requirements](https://www.sqlite.org/wal.html#read_only_databases)
for the shared memory and journal files.

Keep using `Replica.journal` for occasional full reads. In the
[one-CPU replay](../experiments/replica_observer/RESULTS.md), the observer
traded a higher peak memory use for cheaper repeated checks. Checking a
late correction still took much longer than checking an early one.
The wire format and Node.js answer verifier are unchanged.
