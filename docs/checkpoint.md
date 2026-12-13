# Should the desk wait?

A QA agent reviewed a failed build. A lab test independently supported the same QA verdict. While the agent's message was in flight, the build passed. The verdict can survive even though the cited evidence is obsolete. A desk that still sees the failure would accept the old message.

**Ask a trusted source how far the desk must have read.** Choose that source independently of the message. The desk checks its own histories against the answer and rechecks the reviewed decision in the same SQLite transaction. The result can be `held` even when local evidence still agrees with the agent.

Run `python -m examples.checkpoint_demo > checkpoint.html` from a checkout with PremiseWire installed. Open the file and compare a late build update, an unrelated guide edit and a desk already ahead. The offline replay uses four per-attempt checks. The [study](checkpoint-results.md) adds a policy-selected writer set, a fixed application control and ordered retries.

## Try a delayed retry

From the repository root, create a [sender and recipient](handoff.md) and capture a notice. The recipient opts into `inputs` and remembers the largest authority counter it sees. The service name, request and scope are local choices.

```sh
work=$(mktemp -d)
sender="$work/sender.db"
desk="$work/desk.db"
base=examples/network/before.pwn
review=examples/network/after.pwn
latest=examples/network/latest.pwn

premisewire inbox publish "$sender" "$review" --expect-revision 0
premisewire inbox publish "$desk" "$review" --expect-revision 0
premisewire inbox register "$sender" "$base" "$review" qa --request qa-29 --notify desk
premisewire inbox register "$desk" "$base" "$review" qa --request qa-29 \
  --receive desk --guard inputs --ordered
premisewire reply "$base" "$review" qa --request qa-29 > "$work/reply"
premisewire inbox deliver "$sender" "$work/reply" --request qa-29
premisewire inbox prepare-notice "$sender" --request qa-29 --wire > "$work/notice"
```

Simulate two answers from the independent authority. The newer one arrives first. Both attempts should exit 1 and print a decision. The first says `held` with `gate.state="behind"` for `build`. The delayed answer says `held` with `gate.state="older"`. No acknowledgement exists.

```sh
premisewire issue-checkpoint "$review" qa --scope inputs --epoch 1 > "$work/old"
premisewire issue-checkpoint "$latest" qa --scope inputs --epoch 2 > "$work/new"
premisewire inbox receive-notice "$desk" "$work/notice" --request qa-29 \
  --checkpoint "$work/new" || test "$?" = 1
premisewire inbox receive-notice "$desk" "$work/notice" --request qa-29 \
  --checkpoint "$work/old" || test "$?" = 1
```

Publish the missing events. The authority still has the exact same answer at epoch 2. The history check is now `ready` and the ordinary review check returns `stale`. The held message cannot silently become a new review.

```sh
premisewire inbox publish "$desk" "$latest" --expect-revision 1
premisewire inbox receive-notice "$desk" "$work/notice" --request qa-29 \
  --checkpoint "$work/new" || test "$?" = 1
premisewire inbox status "$desk" --request qa-29
```

The request stays pending. Use a new review and `--replaces qa-29` on the desk to retire it permanently. Preserve the baseline, target, destination, guard and ordering. The sender can process a [retirement](handoff.md) for the old request. Discard the temporary directory after this exercise.

## Use Python

This self-contained example simulates a temporary authority outage with unchanged local evidence. In production, obtain the counter, document and unavailable nodes from **one consistent, authenticated read** for each attempt.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from premisewire import ReplyInbox, issue_checkpoint, issue_reply

def document(name):
    return Path(f"examples/network/{name}.pwn").read_text(encoding="utf-8")

before, reviewed = document("before"), document("after")
pair = dict(before=before, reviewed=reviewed, node="qa", request="qa-29")

with TemporaryDirectory() as tmp:
    sender = ReplyInbox(Path(tmp) / "sender.db")
    desk = ReplyInbox(Path(tmp) / "desk.db")
    for box in (sender, desk):
        box.publish(reviewed, expected_revision=0)
    sender.register(**pair, notify="desk")
    desk.register(**pair, receive="desk", guard="inputs", ordered=True)
    sender.deliver(issue_reply(**pair), request="qa-29")
    notice = sender.prepare_notice("qa-29")["notice"]
    offline = issue_checkpoint(reviewed, "qa", scope="inputs", unavailable=["build"], epoch=7)
    wait = desk.receive_notice(notice, request="qa-29", checkpoint=offline)
    assert wait["outcome"] == "held" and wait["ack"] is None
    restored = issue_checkpoint(reviewed, "qa", scope="inputs", epoch=8)
    result = desk.receive_notice(notice, request="qa-29", checkpoint=restored)
    assert result["outcome"] == "recorded" and result["completion"]["epoch"] == 8
    assert sender.acknowledge(result["ack"], request="qa-29")["outcome"] == "acknowledged"
```

Only `outcome="recorded"` represents a new local completion. The SQLite file holds the decision, its local revision, the authority packet digest and any epoch. A separately executed external action has its own failure window.

## Choose what can delay the desk

| Registration | What must match | When to use it |
| --- | --- | --- |
| No guard | Only the installed local review check | Local publication is itself authoritative |
| `snapshot` | Exact whole-network fingerprint with availability | Every difference requires coordination, even when ahead |
| `network` | All declared writer prefixes and availability of all nodes | Even unrelated histories matter |
| `dependencies` | All writers on the target and every transitive upstream node, all selected nodes available | Keep all upstream activity in scope. This is the default of `issue_checkpoint` |
| `inputs` | Same nodes and availability, limited to writers permitted to affect their goals | Ignore writers confined to irrelevant facts |

A writer prefix is all its events through a specified position. A desk can be further along if its digest **at that position** matches. Newer local evidence is still rechecked. An authority with no events for a writer requires no minimum for it.

`inputs` includes inactive alternatives and negated conditions. An editor allowed to write only memos need not delay a build decision. A build writer allowed to write both notes and test results still advances its required prefix with every note. Dropping a whole writer is sound here because a writer can withdraw only its own observations, policies are fixed and all potential dependency paths count. It does not license dropping individual events.

## Interpret a receipt

| `gate.state` | Meaning and response |
| --- | --- |
| `ready` | Compare the local decision with the review. The outcome can still be `stale` or `blocked`. |
| `behind` | At least one required position has yet to arrive. Synchronize and retry. A shorter history may reveal a fork later. |
| `fork` | The recorded hash at a required position differs. Reconcile trusted sources before proceeding. |
| `unavailable` | A selected node is unavailable to either side. Recheck after recovery. |
| `mismatch` | The two full snapshots differ. Inspect the difference or wait for agreement. |
| `older` | This answer predates an accepted authority observation. Obtain a fresh one. |

For a pending request any non-ready gate gives `held` and no acknowledgement. Inspect the `behind`, `fork` and `unavailable` node lists together. The displayed reason gives priority to `older`, then `fork`, `unavailable` and `behind`. Snapshot comparisons have empty lists. A valid duplicate or superseded notice returns its original terminal outcome even if a new gate would hold it. Recover historical acknowledgements and retirements without replay via `notice-ack` and `notice-retirement`.

`receive-notice` exits 0 only for a new completion, 1 for other successful checks and 2 for errors. Scope or policy mismatch, malformed data, missing required fields, unexpected checkpoint arguments and a failed `--expect-revision` check are errors. They leave the request unchanged. The optional revision checks local publication only.

## Ordering and its limits

- Without `--ordered` each call checks only the answer supplied for that attempt. A delayed earlier answer can undo the protection of a later hold. Use ordered mode when retries can cross.
- The authority supplies a durable integer `epoch` in `1..9007199254740991`. Increase it whenever the answer changes, including availability. Never reuse a value with different contents or issue an older history under a newer counter. The desk cannot verify this promise. Keep a single authority and counter sequence for each replacement chain. The examples supply counters manually to simulate that service.
- Under the writer lock the desk saves the highest successfully checked epoch and digest, even on hold. A lower epoch gives `older`. Reusing the highest number with different bytes raises an error. Identical retries are rechecked. A replaced request shares its original counter with every successor, including for delayed checks of retired IDs. Separate registrations and independent files have independent counters.
- The gate reports the incoming `epoch` and `checkpoint` digest and the highest `minimum_epoch`. A rejected older packet's digest does not belong to the higher epoch. The [Node.js comparator](../integrations/node/README.md#remember-ordered-authority-observations) leaves persistence and transaction boundaries to the host.
- This protects against going backwards from a committed observation. It cannot reveal a newer answer that never arrived or a change between the authority read and the local write. If the host cannot reach the authority, wait. Do not fall back to a cached response or a new unguarded registration. An authority requiring freshness at the moment of acceptance must participate in that decision. See [acceptance at the authority](acceptance.md).

## Wire and storage

Send canonical UTF-8 JSON, at most 256 KiB including one optional final LF. Pass raw bytes at a transport boundary. Python also accepts trusted dictionaries. Use lowercase hexadecimal SHA-256 over [canonical JSON](protocol.md) without the LF. No change to the notice or acknowledgement format is required.

Every packet has `format="premisewire/checkpoint/1"`, `node` and `scope`. Only an ordered authority packet adds `epoch`. Snapshot packets add just `snapshot` from `capture_network`. Other scopes add these three fields.

- `policy` hashes `[format, networkName, selected]` where `selected` maps each included node to `[policyDigest, goal, uses]` from its network capture. This binds the selected rules and links.
- `writers` maps every selected node to an object containing every selected real writer. Include empty objects. Each writer maps to `null` or `[sequence, eventDigest]` using the chained [cursor](protocol.md). The synthetic `links` source has no events.
- `unavailable` is the sorted, unique list of selected unavailable nodes. Include it even when empty.

The packet contains names, positions and hashes, omitting observation text. Treat those as potentially sensitive. Anyone with the inputs can compute a digest. Authenticate the authority, desk, sender and route outside this protocol.

Back up first and upgrade all workers using the same file. The first guarded registration atomically upgrades a `PWI1` or `PWI2` file to `PWI3`. Existing pending work, completions and outbox records remain usable. Earlier readers refuse the upgraded file. Keep the inbox and the host's evidence logs. The new index stores 32 bytes per event across the network plus writer rows and database overhead, and one highest pair per observed ordered chain. Even snapshot-only registrations enable this index. The inbox cannot reconstruct missing evidence. Restoring an older backup can lose ordering and deduplication records.
