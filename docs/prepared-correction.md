# Follow one approved correction

Use this Python reader when an assistant repeatedly checks the same
approved change. For example, QA corrected a failed export to passed,
and a dashboard should keep showing the latest reports until the review
closes. The reader verifies the historical change once. It checks the
current publication, reports and display permission again on every read.

For several approvals that must be shown together, a
[correction group](correction-group.md) can reuse a single receiving
journal and check all permissions together.

## Try a missed delivery

Run the [example](../examples/prepared_correction_demo.py) from a checkout.
It creates temporary databases with fictional reports.

```sh
export PYTHONPATH=src
python3 -m examples.prepared_correction_demo
```

```text
QA approved the corrected East export report.
Current east.pass    supported
Active reports    1 for, 0 against
A newer report exists. The previous answer was withheld.
Current east.pass    conflict
Active reports    1 for, 1 against
At correction    supported
Access renewed. The previous receipt was rejected.
Current east.pass    conflict
Active reports    1 for, 1 against
At correction    supported
```

Add `--scenario revoked` to withdraw the last grant. The example exits
with code 2 and withholds the final display.

## Integrate a reader

Use the approved packet and the two independently trusted journals from
the [original edit](correction-edit.md). Pass the exact intent, review
database identity and original write grant generation. The host separately
authorizes the reader to fetch and store the entire journal. A display
grant alone is insufficient.

```python
import premisewire as pw


def follow(data, before, after, edit, review_id, generation, store, latest, fetch):
    with pw.prepare_correction(
        data, before, after, edit, review_id=review_id, generation=generation
    ) as reader:
        reader.refresh(store, latest=latest, fetch=fetch)
        yield reader.render(store.read(), latest=latest)
        # Check again when the host asks for the next display.
        yield reader.render(store.read(), latest=latest)
```

The example above keeps the session open between two requests. Consume it
on the same thread. Close the generator if the user leaves early.
Catch `pw.WireError` at the display boundary and withhold the answer.
If the publication has advanced, obtain fresh authorization and use
`refresh` again. A refusal can follow a successful store update.

| Method | What it checks or returns |
| --- | --- |
| `reader.answer(current, latest=latest)` | Fresh structured verdict, counts and receipt fields |
| `reader.render(current, latest=latest)` | Fresh text without original evidence or request details |
| `reader.verify(packet, current, latest=latest)` | Exact peer bytes against the current authorized answer |
| `reader.refresh(store, latest=latest, fetch=fetch)` | Current answer after retrieving at most one missing journal suffix |

The callbacks follow the [current answer contract](correction-answer.md).
Bind `latest()` to the authenticated user, review and application session.
It must check the grant for this receiver, claim and approved closing pin
against the authoritative publication. Renewals require a new display
generation, even if the pin is unchanged. The library checks the grant
before and after counting, and again after a fetch before saving. A
[local observer](replica-observer.md) can provide the live source pin
and suffixes. The host remains responsible for authorization and for
any changes after the last check.

## What can be reused?

The context holds a digest of the verified edit, its closing pin, the
claim and the historical verdict. It keeps no answer, live grant,
historical journal or evidence text. The digest binds the approval to
its original review, intent, history and write generation. The
[Node.js verifier](../integrations/node/README.md#show-the-current-answer-after-a-correction)
continues to check ordinary answer packets against its own trusted inputs.

- Open a new reader when the review, intent, evidence or trusted history
  changes. A different review can have identical journal pins. The host
  chooses the correct review for each request.
- Use a single `with` block on the preparing thread and process. Calls
  cannot overlap or reenter through a callback. Exiting drops the checked
  edit. A reader cannot be copied, serialized or reopened.
- After a restart, recover the original inputs from trusted storage and
  prepare again. The saved receiving journal alone cannot reconstruct
  the approval. The reader offers no authentication of its own.

For a single request, the ordinary functions remain a good default.
The [paired measurements](../experiments/prepared_correction/RESULTS.md)
separate setup, recovery, repeated display and restart costs.
