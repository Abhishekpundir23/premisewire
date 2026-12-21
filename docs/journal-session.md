# Keep a reviewer open across deliveries

A maintenance desk needs to close a printer ticket. Two workers see the passing test. The intake worker records a jam, commits the save and loses its reply. A backup worker receives the same alert. Later a technician discovers that a different printer jammed.

```sh
python3 -m examples.journal_session_demo
python3 -m examples.journal_session_demo --json
```

The retry adds zero saves. The final receipt matches the first one, yet a [watch](watch.md) recovers the temporary hold after a restart. The JSON export includes the three ordinary [journal](journal.md) frames. The [Node.js test](../tests/test_journal_session_demo.py) replays the same messages in an independent reader.

## Choose a connection lifetime

| Workload | Recommended API |
| --- | --- |
| A command or an occasional correction | Use `store.apply` for a full reconstruction inside each write. |
| Several deliveries to a trusted local SQLite file | Open `store.session` once. Each successful call still commits independently. |
| Independent inspection or restart | Use `store.read()` and check the resulting pin against an independent record. Use `Watch.replay` to recover an interval. |

The [paired measurement](../experiments/journal_session/RESULTS.md) includes opening and closing costs. Reopening a session for every message repeats the initial reconstruction. A session with cached events still has to validate the supplied event list.

## Run a small example

This example uses a local fixture in place of independently trusted pins. Production callers must authenticate the policy, receiver, opening pin and each target through their own authority. Never obtain the trusted opening solely from the database being checked.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import Journal, JournalStore, Watch, parse

policy, events = parse("""wire 1 workshop
source bench ready
source desk fault
rule release close <- ready
rule hold !close <- fault
bench:1 + ready "Test passed"
desk:1 + fault "Jam reported"
desk:2 - desk:1 "Different printer"
""")
groups = [dict(kind="commit", events=[e.id]) for e in events]
opening, alert, fixed = [
    Journal(policy, "printer", events[:n], boundaries=groups[:n]) for n in (1, 2, 3)
]

with TemporaryDirectory() as folder:
    store = JournalStore(Path(folder) / "review.db", policy, "printer")
    store.apply(opening.update(), target=opening.pin)
    packet = alert.update(opening.pin)
    with store.session(target=opening.pin) as writer:
        initial = Watch(writer.journal, ["close"])
        saved = writer.apply(packet, target=alert.pin)
        assert writer.apply(packet, target=alert.pin).pin == saved.pin
        latest = writer.apply(fixed.update(alert.pin), target=fixed.pin)
        live, report = initial.follow(latest, target=fixed.pin)

    restart, recovered = Watch.replay(
        store.read(), ["close"], since=opening.pin, target=fixed.pin
    )
    assert restart.receipt("close") == initial.receipt("close") == live.receipt("close")
    assert recovered == report
    assert report["answers"]["close"]["findings"]["conflict"] == "yes"
```

## What the session checks

1. Entry opens a private connection, takes the SQLite writer lock, rebuilds every publication and checks the opening pin. It releases the transaction before handing control to the caller. `writer.journal` is the last acknowledged snapshot. It does not poll other writers.
2. Each `apply` verifies the delivery against that snapshot and the trusted target before taking a writer lock. Use the same `cache=` argument as `Journal.apply` for a cached frame. The caller can retain an earlier snapshot.
3. Under [BEGIN IMMEDIATE](https://www.sqlite.org/lang_transaction.html), the session compares [data_version](https://www.sqlite.org/pragma.html#pragma_data_version) on the same connection. It can reuse its checked prefix when the version and header still match. A peer commit, missing counter or invalidated cache requires full validation. The counter is sampled while the writer lock is held.
4. If the saved history matches the opening for this delivery, append only the new groups. If another writer has already saved the exact result, acknowledge it without inserting anything. A different history is refused even if it ends with the same verdict. A malformed retry fails before acknowledgment.
5. Publish the new snapshot to the caller only after SQLite commits. Writes that skip rows or cause additional changes through a trigger fail and roll back. SQLite's [change count](https://www.sqlite.org/c3ref/total_changes.html) includes trigger writes. The change counter and the journal pin serve different purposes.

Suppose the session remembers save 1. A peer commits save 2 while this worker is idle. A verified update from 1 to 2 can confirm that commit. Going straight from 1 to 3 would skip a peer acknowledgment and is refused, as is a transfer from 0 to 2 based on a different opening. Confirm 1 to 2 before continuing, or reopen at the independently trusted tip. Once the session itself holds save 2, it can verify an exact replay of the saved sequence from 0 to 2.

## Recovery and limits

- **Lost reply.** A backup that retained the same opening can submit the same verified update. After losing local state, reopen at the independently confirmed current pin. If the commit outcome is uncertain, verify which trusted history was saved before resuming. Replay the missed interval from the last acknowledged pin.
- **Competing writer.** A valid later extension beyond the intended target still causes a refusal. Obtain the new trusted tip, reopen and review the intervening saves. Never overwrite the other branch automatically.
- **Changed storage.** Edits through another SQLite connection cause reconstruction. The [recovery tests](../tests/test_journal_session_recovery.py) change evidence without changing the header, shift publication boundaries, roll back a valid prefix and interrupt writers on both sides of commit. A successful verdict alone would miss some of these changes.
- **Trust boundary.** Use the session on one thread and in the process that opened it. SQLite's counter tracks other committed transactions. It cannot establish disk integrity or detect every raw file edit. Never replace, unlink or copy over a live database or use an inherited connection after a [fork](https://www.sqlite.org/howtocorrupt.html). The file identity check catches some path changes only. Use dedicated tables without custom triggers. If file integrity is uncertain, stop the session, reopen through a fresh connection and validate against independent pins.
- **Persistence.** No schema migration or new wire format is required. A strictly read-only store cannot open a writer session. A writable opener may first need to recover an interrupted transaction. The existing event and packet limits still apply.
