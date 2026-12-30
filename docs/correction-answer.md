# Show the current answer after a correction

QA corrected an earlier report to say that an export passed. Audit later
reported a failure. Showing QA's approved answer from yesterday would
hide the disagreement. A reader with both reports should show **conflict**.

For repeated checks against one local SQLite source, the optional
[replica observer](replica-observer.md) can supply the live pin and
missing reports. The host still checks each display grant independently.

For repeated questions about one approval, [prepare the historical
edit once](prepared-correction.md). You can combine this with the
source observer. Every live grant and report check still runs.

## Try the offline example

The [demo](../examples/correction_answer_demo.py) uses temporary databases
and fictional reports. From the project checkout, run

```sh
export PYTHONPATH=src
python3 -m examples.correction_answer_demo
```

```text
QA corrected the East export from failed to passed.
Current east.pass    supported
Active reports    1 for, 0 against
The reader missed an update.
Current correction answer unavailable.
Restarting and fetching the missing report.
The reader rejected a late copy of the earlier correction.
Current east.pass    conflict
Active reports    1 for, 1 against
At correction    supported
```

Add `--scenario revoked` to revoke access after the reader catches up.
The final display is withheld and the command exits with code 2. Clear
any earlier result on refusal. An unavailable answer differs from a
verified `unknown`, which means neither side has an active report.

## Display an authorized result

Retain the [approved change](correction-edit.md), the exact intent, the
original review queue ID, the write generation and the independent
journals before and after publication. Give the reader the latest journal
it actually holds, even if delivery may have fallen behind.

```python
import premisewire as pw

def show(data, before, after, current, edit, review_id, generation, latest):
    try:
        return pw.render_correction_answer(
            data, before, after, current, edit,
            review_id=review_id, generation=generation, latest=latest,
        )
    except pw.WireError:
        return "Current correction answer unavailable."
```

The synchronous, zero-argument `latest()` reader belongs to the
authenticated host. Return `None` to deny access or a fresh dictionary
with exactly these fields.

| Field | Meaning |
| --- | --- |
| `scope` | `correction-answer` |
| `receiver` | The authorized journal receiver |
| `goal` | The positive claim covered by the correction |
| `after` | The trusted closing pin of the approved change |
| `pin` | The latest trusted publication pin for this receiver |
| `generation` | Display grant number from 1 through 2,147,483,647 |

Read the current pin independently of the candidate answer or local
copy. Reusing a cached pin as the authority defeats freshness checks.
Bind the grant to the authenticated user and application session. It
authorizes both verdicts and the counts. Never reuse a generation after
access changes. The `generation` argument supplied to `show` identifies
the original **write** authority and stays fixed.

The reader verifies the original change and requires its exact closing
pin in the supplied history. It checks the grant before and after counting
active assertions. Every report contributes separately. Two reports from
one writer do not imply two independent votes. A withdrawal removes only
its named assertion. Rules cannot derive a claim that is also a source
input, so these counts suffice for the edited claim. The text includes
the historical verdict whenever the publication pin has advanced, even
if the verdict is unchanged.

## Catch up after losing a delivery

The Python helper can fill in a missing suffix on demand. Start a
[JournalStore](../src/premisewire/journal_store.py) with the verified
closing journal. Keep the same private SQLite file across restarts. The
host must separately authorize reading, transporting and storing the
full journal, which can include unrelated evidence.

```python
def catch_up(data, before, after, store, edit, review_id, generation, latest, source):
    def fetch(saved_pin, target_pin):
        journal = source.journal(after.receiver)
        if journal.pin != target_pin:
            raise pw.WireError("The source advanced.")
        return journal.update(saved_pin)

    return pw.refresh_correction_answer(
        data, before, after, store, edit, review_id=review_id,
        generation=generation, latest=latest, fetch=fetch,
    )
```

If the store is current, the helper makes no fetch. Otherwise it requests
one complete update from the saved pin to the authorized target. A
read-only store cannot request a missing update. No SQLite transaction
spans the fetch. The reader checks the grant again before saving, checks
the reply against the requested starting pin and rechecks authorization
before returning the answer. A concurrent matching delivery is harmless.
A different intervening delivery requires a new read.

A refusal can occur **after** a valid update was persisted. Do not revert
the journal or fall back to the last display. Reopen the store and obtain
a fresh grant before trying again. No sampled check can detect a publication
or revocation that happens after the final read. Coordinate display with
the host's permission and publication changes where that matters.

## Exchange a checked answer

`correction_answer` returns a dictionary. `refresh_correction_answer`
returns the same shape after any catch-up. Send `pw.canonical(row).encode()`
only to an authorized peer. Supply those bytes first to
`verify_correction_answer` followed by the same inputs as
`correction_answer`. The peer recomputes every field with its own current
grant. The [Node.js API](../integrations/node/README.md#show-the-current-answer-after-a-correction)
checks the same bytes and renders the same text.

The `premisewire/correction-answer/1` packet is capped at 1,024 bytes.
It binds the digest of the verified change, receiver, goal, historical
and current pins, display generation, both verdicts and the counts for
and against. It omits evidence text, requests and report IDs. Treat even
the counts and conclusions as private. A digest alone proves neither
identity nor permission.

See the [delivery comparison](../experiments/correction_answers/RESULTS.md)
for the measured trade-offs between a saved answer and a fresh read.
