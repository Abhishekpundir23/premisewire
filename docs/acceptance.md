# Record a decision where the evidence changes

A reviewer asks to withdraw an earlier approval because Build 29 failed. The release desk checks twice. Build 30 passes between the second check and the write. The desk can still record the withdrawal against obsolete evidence.

If one service controls publication and acceptance, give both operations the **same database transaction boundary**. The writer that goes first determines what the acceptance sees. When the new build commits first, the old request stays pending. When the withdrawal commits first, it remains a historical fact. A desk receiving that fact after Build 30 must not repeat the withdrawal.

Run `python -m examples.acceptance_demo > acceptance.html` with the package installed from a checkout. Open the file, move the update across the decision and try losing the confirmation. See the [five-way comparison](acceptance-results.md) for controls and limitations.

When a recipient needs a current answer, [assess the archive against a fresh publication](temporal.md). A saved acceptance remains valid as a historical record when a later correction makes its citation obsolete.

## Choose who decides

| What the receiver needs | Operation | Who decides |
| --- | --- | --- |
| Decide against the desk's own published evidence | [Live notice](handoff.md) | Receiving desk |
| Wait until the desk includes a known writer history | [Guarded notice](checkpoint.md) | Receiving desk after an independent check |
| Save a decision that was current when the source committed it | Historical acceptance | Publishing authority. A separate archive retains the result |

This choice changes the meaning of a write. **Use historical acceptance only for decisions the publishing service owns.** All relevant corrections and changes in availability must enter through that authority's `publish` operation. A lagging copy of a CI feed can still miss an upstream change. This protocol orders the authority's own publications. It cannot atomically release software, send mail, update another system or prove an observation truthful.

## Reproduce a lost response

Run from the project root with PremiseWire installed. Both the reviewer and the authority know the request, baseline, target and review. The host chooses the authority and destination independently of incoming messages. The example uses a local file for each service and a trusted historical copy of each publication.

```sh
work=$(mktemp -d)
source_db="$work/builds.db"
archive_db="$work/desk.db"
base=examples/network/before.pwn
review=examples/network/after.pwn
latest=examples/network/latest.pwn

premisewire inbox publish "$source_db" "$review" --expect-revision 0
premisewire inbox register "$source_db" "$base" "$review" release \
  --request review-29 --authority builds --archive desk
premisewire reply "$base" "$review" release --request review-29 > "$work/reply"
premisewire inbox deliver "$source_db" "$work/reply" --request review-29 > /dev/null
```

The last command loses its response after the authority commits. Now a correction arrives. Look up the saved result using the original ID. Reading an acceptance never reopens the decision.

```sh
premisewire inbox publish "$source_db" "$latest" --expect-revision 1
premisewire inbox unconfirmed "$source_db"
premisewire inbox acceptance "$source_db" --request review-29 > "$work/record"
premisewire archive verify "$work/record" --authority builds --destination desk \
  --request review-29 --node release --revision 1 \
  --before "$base" --reviewed "$review" --accepted "$review"
```

`at_acceptance.current` is true at **revision 1**. The authority is already at revision 2. The trusted archive knows the revision and its historical document through a separate channel. Substituting `"$latest"` for the accepted history is an error.

```sh
premisewire archive record "$archive_db" "$work/record" \
  --authority builds --destination desk --request review-29 --node release \
  --revision 1 --before "$base" --reviewed "$review" --accepted "$review"
premisewire archive get "$archive_db" --authority builds --destination desk --request review-29
premisewire archive ack "$archive_db" --authority builds --destination desk \
  --request review-29 > "$work/ack"
premisewire inbox confirm "$source_db" "$work/ack" --request review-29
premisewire inbox unconfirmed "$source_db"
```

The queue is now empty. The original acceptance remains available on both sides. Neither database performs a release. The example files are disposable.

## Python workflow

This time the correction commits first. QA still has independent support for its verdict, but the cited build changed. The separate support desk depends only on documentation. The same update leaves that review valid.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from premisewire import AcceptanceLog, ReplyInbox, issue_reply, verify_acceptance

def source(name):
    return Path(f"examples/network/{name}.pwn").read_text(encoding="utf-8")

base, review, latest = map(source, ("before", "after", "latest"))
with TemporaryDirectory() as folder:
    builds = ReplyInbox(Path(folder) / "builds.db")
    desk = AcceptanceLog(Path(folder) / "desk.db")
    builds.publish(review, expected_revision=0)
    orders = {
        node: dict(before=base, reviewed=review, node=node, request=f"{node}-29")
        for node in ("qa", "support")
    }
    for order in orders.values():
        builds.register(**order, authority="builds", archive="desk")
    head = builds.publish(latest, expected_revision=1)
    qa = builds.deliver(issue_reply(**orders["qa"]), request="qa-29")
    assert qa["outcome"] == "stale" and qa["acceptance"] is None

    order = orders["support"]
    reply = issue_reply(**order)
    saved = builds.deliver(reply, request="support-29")
    record = saved["acceptance"]
    trusted = dict(**order, authority="builds", destination="desk",
                   accepted=latest, revision=head["revision"])
    assert verify_acceptance(record, **trusted)["current"]
    first = desk.record(record, **trusted)
    assert first["outcome"] == "archived"
    assert desk.record(record, **trusted)["outcome"] == "duplicate"
    ack = desk.ack("support-29", authority="builds", destination="desk")
    assert builds.confirm(ack, request="support-29")["outcome"] == "confirmed"
    assert builds.unconfirmed()["requests"] == []
```

`verify_acceptance` and the [Node.js reader](../integrations/node/README.md#verify-an-authoritys-saved-decision) return the delivery check **at acceptance**. To ask about current evidence, use a fresh [reply check](reply.md) against an independently selected current publication. If a new action is required, make a new decision.

## Recovery rules

1. Register `authority` and `archive` together. This route excludes `notify`, `receive` and checkpoint guards. Each authority inbox has one stable authority name. Each request is unique within that file. A pending replacement keeps the route, baseline and target. Use a fresh ID for a new decision.
2. Submit the exact reply through `deliver`. The authority matches the registered reply, reads the latest publication, checks the linked receipt and writes the completion and archive obligation under one SQLite writer lock. The optional `expected_revision` also requires the exact publication number. Supplying it can reject unrelated updates. If the authority is unreachable, wait and reconcile by ID.
3. Only `recorded` means a new local decision. `blocked` and `stale` leave the request pending. `superseded` is permanently closed. These three have no acceptance. `duplicate` returns the original acceptance plus a fresh delivery check that may now disagree. A failed queue insert rolls back the entire transaction.
4. Look up `acceptance(request)` after a lost response. Page through `unconfirmed(after=..., limit=...)` to recover unsent records. Pagination uses request ID order. Restart from the beginning on a later pass so concurrent inserts before the cursor are included. Newer publications do not suppress historical transmission.
5. Resolve the trusted authority, destination, request, target, revision, baseline, review and accepted history independently. Preserve unavailable-node sets at both review and acceptance. Pass `reviewed_unavailable` and `unavailable` in Python, or repeat `--reviewed-unavailable` and `--unavailable` at the CLI. Never let the packet choose a database, file or trusted revision.
6. Record the acceptance in a separate `AcceptanceLog`. A transaction inserts once for `(authority, request)`. An exact retry returns `duplicate` with the same acknowledgement. A conflicting record, destination or different snapshot at the same authority revision is an error. Different revisions can arrive out of order. The archive verifies each historic review independently. The host is responsible for ordering the authority's publications.
7. After a lost response, recover `ack` from the archive or resubmit the same verified record. Only a matching authenticated acknowledgement clears the authority's queue. Repeating `confirm` returns `duplicate`. Keep the underlying records indefinitely while old messages or restored backups could reappear.

`inbox deliver` and `archive record` exit 0 for a new write and 1 for a checked non-write. Read the JSON in either case. `inbox acceptance`, `archive get` and `archive ack` exit 1 with empty stdout for a known pending or absent result in an initialized store. Unknown inbox requests, missing databases on lookup, invalid inputs and mismatches exit 2. `archive verify` performs no write. `inbox confirm` succeeds on a repeated valid acknowledgement. At most one input can use stdin.

## Format and trust

The acceptance contains exactly `format` (`premisewire/acceptance/1`), `authority`, `destination`, the complete checked `reply`, the authority's positive integer `revision`, the `snapshot` fingerprint at acceptance and `id`. Hash the [canonical JSON](protocol.md) array `[format, authority, destination, reply, revision, snapshot]` with SHA-256 and encode it as lowercase hex. Revisions are at most 9007199254740991. The acknowledgement has exactly `format` (`premisewire/acceptance-ack/1`), `authority`, `destination`, `request` and that same `id`. Identifiers match `[a-z][a-z0-9_-]{0,47}`. Use canonical UTF-8, at most one final LF and at most 2,048 bytes for an acceptance or 1,024 for an acknowledgement. Exclude the LF from the hash. Use original bytes across the transport boundary.

Anyone with the inputs can compute these values. Authenticate both services and protect the evidence separately. The verifier checks whether the historical evidence supports the bound reply. A digest alone cannot prove a commit. Keep trusted revision-to-document mappings and availability alongside your evidence logs. Neither the archive nor the inbox stores the full evidence text. An older backup may lose decisions, deduplication records or archive confirmations.

Before upgrading, back up and update every worker sharing an inbox. First authority registration atomically upgrades the file to `PWI4`. Existing ordinary requests, notice routes and ordered guards remain usable. Prior clients refuse the upgraded file. The archive uses `PWA1` and must have a different path.
