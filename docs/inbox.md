# Record a checked reply once

Two workers receive the same [review reply](reply.md). A correction might arrive between them. Both workers use one `ReplyInbox` file. The first worker to commit a current reply records the result and the exact checkpoint. Subsequent workers can see the saved decision and check how it holds up now. Missing or superseded evidence cannot complete a pending request.

The guarantee is **at most one local completion per request ID**. It becomes one when a valid, current delivery commits. A crash before commit still requires a retry. Use one ID for all attempts at the same work. If the evidence changes and a new review replaces the old one, explicitly link the two IDs.

## Try it

From a checkout with PremiseWire installed, run `python -m examples.inbox_demo > inbox.html` and open the file. Select **Before both**, **Between** and **After both**. Move the restart with the arrows. Each of the 24 orders was run against its own SQLite file when generating the page. The HTML replays the results offline.

For a real local database start in the repository root. These commands use separate processes.

```sh
work=$(mktemp -d)
db="$work/qa.sqlite"
base=examples/network/before.pwn
review=examples/network/after.pwn
next=examples/network/latest.pwn

premisewire inbox publish "$db" "$review" --expect-revision 0
premisewire inbox register "$db" "$base" "$review" qa --request qa-29
premisewire reply "$base" "$review" qa --request qa-29 > "$work/reply.json"
premisewire inbox pending "$db"
premisewire inbox deliver "$db" "$work/reply.json" --request qa-29
premisewire inbox publish "$db" "$next" --expect-revision 1
premisewire inbox status "$db" --request qa-29
```

Now retry the exact reply, as if the first worker never received its acknowledgement.

```sh
premisewire inbox deliver "$db" "$work/reply.json" --request qa-29
```

The retry deliberately exits 1. `outcome` is `duplicate`. The saved `completion.revision` is 1. The new `revision` is 2 and `delivery.state` is `stale`. Build 30 arrived between the two attempts. Both replies would recommend refreshing a citation, but the citation from build 29 no longer applies. Reading `completion.delivery.current` alone would tell you only what was valid at revision 1.

## Call from Python

Here the new build arrives **before** the first delivery. The old reply can no longer complete the request. Register a replacement and retire its predecessor in one transaction.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from premisewire import ReplyInbox, canonical, issue_reply

before, review, latest = (
    Path(f"examples/network/{name}.pwn").read_text(encoding="utf-8")
    for name in ("before", "after", "latest")
)
with TemporaryDirectory() as folder:
    path = Path(folder) / "reviews.db"
    inbox = ReplyInbox(path)
    head = inbox.publish(review, expected_revision=0)
    inbox.register(before, review, "qa", request="qa-29")
    old = canonical(issue_reply(before, review, "qa", request="qa-29")).encode()
    inbox.publish(latest, expected_revision=head["revision"])

    assert inbox.deliver(old, request="qa-29")["outcome"] == "stale"
    inbox.register(before, latest, "qa", request="qa-30", replaces="qa-29")
    new = canonical(issue_reply(before, latest, "qa", request="qa-30")).encode()
    assert inbox.deliver(new, request="qa-30")["outcome"] == "recorded"

    again = ReplyInbox(path)
    assert again.deliver(new, request="qa-30")["outcome"] == "duplicate"
    assert again.deliver(old, request="qa-29")["outcome"] == "superseded"
    assert again.pending()["requests"] == []
```

The CLI equivalent for registering the replacement is `premisewire inbox register "$db" "$base" "$next" qa --request qa-30 --replaces qa-29`. This requires a **pending** original. The first shell example already completed it.

## Interpret delivery

| `outcome` | CLI exit | Local result | What to do |
| --- | ---: | --- | --- |
| `recorded` | 0 | This call wrote a completion. | Read the saved revision and delivery. A verdict can recommend withdrawal or pause. |
| `duplicate` | 1 | A previous call already committed. | Use the historical completion for reconciliation and the fresh check for current evidence. |
| `superseded` | 1 | The host retired this request. | Follow `superseded_by` to its immediate successor. Even a current old receipt cannot reopen it. |
| `stale` | 1 | The request remains pending. | Review `delivery.origins`. Request a replacement when appropriate. |
| `blocked` | 1 | The request remains pending. | Restore the sources in `delivery.missing`, publish and retry. |
| Error | 2 | No successful delivery result was returned. | Check stderr. After an interruption, look up the ID or retry it. |

`delivery` uses the same [fields as full replay](reply.md#read-the-result). `revision` identifies the latest checkpoint consulted **inside this transaction**. `completion` is either null or the original `{revision, delivery}` pair. [Guarded receipts](checkpoint.md) also store the authority checkpoint digest and, for ordered requests, its epoch. A newer publication may commit before the caller sees a result. No check grants release permission.

## Operating rules

1. **Publish from a trusted host.** Use one local file per network. Only `publish(..., expected_revision=0)` can initialize it. Read `checkpoint()` or `inbox checkpoint DB` to get the current `revision`, `snapshot` fingerprint and `unavailable` list. Each subsequent publish needs the current revision. Publishing identical content at that revision leaves it unchanged. Removing and restoring a source advances the revision twice, even if the original fingerprint returns. After a conflict, reread and reconcile the authoritative inputs. Blindly retrying with a larger revision can revert availability.
2. **Preserve the entire writer history.** Supply a full trusted network document on publication, including each missing source's last known prefix. Set `unavailable=["build"]` or repeat `--unavailable NAME` to withhold results. The network name, nodes, goals, links and policies must match. Every writer must extend its stored prefix, including unrelated and unavailable writers. An inbox cannot discover an unpublished correction.
3. **Register before dispatch.** Select the baseline, reviewed documents, availability, target and unique ID in the receiver. The baseline must support the target. The initial review must match the installed fingerprint and have all relevant inputs available. Use the same availability for `register` and `issue_reply`. An exact registration retry returns the saved state even after the head advances. Rebinding an ID fails.
4. **Keep retries on one ID.** Pass the expected request separately from the reply. Use the original canonical wire bytes, up to 1 KiB, with at most one final LF. `deliver(..., expected_revision=n)` or `--expect-revision n` optionally rejects even unrelated advances. Without this pin, a reply can remain current across changes to unrelated nodes. The committed result and publication cannot interleave because both use `BEGIN IMMEDIATE`.
5. **Link replacements explicitly.** `replaces` requires the same target and baseline. If an older delivery wins, replacement fails without opening another ID. If replacement wins, the retired request can never complete. A fresh ID without `replaces` is independent. The application still decides which reviews represent the same work.
6. **Recover after a restart.** `status(request)` gives `pending`, `completed` or `superseded` with the saved result or successor. `pending(limit=100, after=None)` returns open IDs, nodes and the two source fingerprints in lexical order. Pass `next` to `after` until null. The CLI takes `--limit` (1–1,000) and `--after ID`. Each page observes a new transaction. Start a new scan to catch concurrent insertions before the last cursor. Recover the original documents from the host if a new reply must be issued.

## Boundaries

The SQLite file is trusted and private. It contains the latest evaluated network, writer cursors, the expected replies, relevant local evidence hashes and completion records. Raw observations stay with the host. Keep the underlying histories separately for audits. IDs, topology, verdicts and hashes can still be sensitive. Protect the directory, use a local filesystem with reliable SQLite locking and keep backups consistent. There is no automatic expiry. Deleting, forking or restoring an older file can lose deduplication history.

The host authenticates participants and chooses checkpoints. A host that serializes all updates with the decision can [archive its acceptance](acceptance.md) for later verification. Use the [optional handoff protocol](handoff.md) to queue a notice for a cooperating recipient when the local result commits. A routed replacement must keep the same role, destination and checkpoint settings. The inbox is a Python and CLI feature. MCP tools remain read-only. A local commit cannot make an arbitrary external action happen exactly once.

[Read the concurrency checks and storage comparison](inbox-results.md).
