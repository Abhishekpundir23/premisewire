# Approve a correction and verify the answer after restart

A reviewer has selected `qa:4`, the report that the East map export failed.
The writer checks the final log and finds that the export passed. Which
claim was selected and what the writer authorizes are separate decisions.
The [queue](correction-queue.md) stores the first. The writer supplies the
second to the [replica](../src/premisewire/store.py).

## Try the offline workflow

The [example](../examples/correction_edit_demo.py) uses fictional reports and
temporary databases. Run it without `--approve` to preview the change. With
approval it deliberately drops the first confirmation and reopens both
stores before trying again.

```sh
export PYTHONPATH=src
python3 -m examples.correction_edit_demo --approve
```

```text
QA selected qa:4 for review. East was marked failed.
Proposed east.midnight    refuted -> supported
Evidence    The final East export passed validation.
Confirmation lost. Reopening the replica and review queue.
Retry    duplicate
Verified east.midnight    supported
```

Add `--scenario changed` or `--scenario revoked` to the approval command.
The first withdraws the selected report before confirmation. The second
revokes the write grant. Both refuse the proposed edit and exit with code 2.

## Preview the exact intent

Use the same authenticated conversation, review sequence, final stage,
writer, request and selected assertion as the saved decision. Supply new
evidence separately. The host must preserve the original queue identity,
receiver and replica binding. An identical copy of a database has the same
logical identity.

```python
import premisewire as pw

def prepare_change(replica, queue, request, latest, permission):
    edit = pw.CorrectionEdit(
        conversation="map-a", sequence=1, stage="expanded",
        writer="qa", target="qa:4", request=request,
        replacement="east.midnight",
        evidence="The final East export passed validation.",
    )
    before = replica.journal("desk")
    review_id = pw.correction_queue_id(queue)
    change = pw.preview_correction(
        replica, queue, edit, receiver="desk",
        latest=latest, permission=permission,
    )
    if before.pin != change["before"]:
        raise pw.WireError("Review the current history again")
    return edit, before, review_id, pw.canonical(change).encode()
```

Only a selected, active assertion owned by the writer is eligible. A
replacement must be the opposite literal of the same claim. For example,
`!east.midnight` can become `east.midnight`. Use `replacement=None` for a
withdrawal. The old evidence remains in history. An unanswered menu,
Show all and None of these cannot authorize an edit.

The host supplies two synchronous, zero-argument readers. Keep them fast,
local and free of side effects. Each returns a fresh dictionary or denies
by returning `None`.

| Reader | Scope | Required fields in addition to `scope` |
| --- | --- | --- |
| `latest` | `correction-choices` | Current menu `pin`, `writer` and display `generation` |
| `permission` | `correction-write` | Current replica journal `pin`, `writer` and write `generation` |

A grant generation is an integer from 1 to 2,147,483,647. Change it when
permission changes and never reuse it for a new grant. A callback that
reads a journal should use a separate reader of the committed state.
Neither callback should try to write to the two databases. The write
reader is sampled before and after staging the change, while other readers
still see the opening publication. The host must serialize permission
changes with authorization when that guarantee matters. These samples
cannot atomically lock a separate permission service.

## Confirm only after inspection

Show the original assertion and evidence alongside the proposed withdrawal
or replacement, the new evidence, and the projected `prior` and `status`.
Retain the exact approved bytes, intent, opening journal, review ID and
write generation in trusted local storage before submitting. Bind approval
to all of them. A digest or a Boolean supplied by the remote requester
cannot authenticate consent.

```python
def publish(replica, queue, edit, data, latest, permission, *, approved):
    return pw.confirm_correction(
        replica, queue, edit, data, receiver="desk", latest=latest,
        permission=permission, approved=approved,
    )
```

The application must explicitly pass the Boolean `True`. Confirmation
rechecks the recorded review, displayed menu, current grants and exact
preview under the replica writer lock. It appends the withdrawal and any
replacement as **one commit**. The two events carry the same reason. No
reader of committed publications sees a temporary gap between them. The
first successful call returns `{"outcome":"recorded","change":...}`.

The writer initializes an additive `pw_correction_edits` table in the
replica and stores the recovery record in the same transaction as the
events. The review queue is only read. Use separate, private SQLite files
on stable local storage. Protect journals, backups, receipts and side files.
These files are unencrypted. This operation adds no distributed transaction
or automatic external action.

## Recover a missing receipt

Reopen the same databases and use the saved approval and exact inputs.
A matching retry at the original closing pin returns `duplicate` without
appending anything. The retry checks the stored decision, menu binding,
committed history and live write grant at the closing pin with the original
write generation. It never reopens the old display. A different edit,
renewed write permission, a further publication or an inconsistent saved
record prevents automatic recovery. A refusal does not establish whether
the first call committed. Inspect the original history before proceeding.

## Verify with a second reader

The preview and the committed change have identical canonical bytes. The
packet alone cannot establish publication. Obtain both journal pins from
a trusted source independent of the packet. The second reader can apply a
journal update to the opening using the known closing pin. Then verify
the one complete commit against the original approved intent.

```python
def check(data, before, delta, closing_pin, edit, review_id, generation):
    after = before.apply(delta, target=closing_pin)
    return pw.verify_correction_change(
        data, before, after, edit, review_id=review_id, generation=generation,
    )
```

In Node.js use [`verifyCorrectionChange`](../integrations/node/README.md#verify-an-approved-correction-after-restart).
The [paired replay](../experiments/correction_edits/peer.mjs) shows the
two-frame exchange. Both readers recompute the answer for the positive
claim. Independent support may preserve an answer after a withdrawal.
A reversal may leave conflicting reports. A historical check establishes
what followed at that boundary. Check freshness and permission again
before presenting it as the [current answer](correction-answer.md).

The `premisewire/correction-edit/1` packet accepts up to 1,024 canonical UTF-8
bytes. It carries the two journal pins, goal, prior and resulting verdicts,
new event IDs and a context digest over the format, queue ID, write grant
generation and all eight fields of the edit. It omits request and evidence
text, but the accompanying journal can contain both sensitive claims and
evidence. Share it only with authorized recipients.
