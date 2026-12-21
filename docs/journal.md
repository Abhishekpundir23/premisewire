# Send the decisions since a reviewer's last check

A lab reports that an installer failed, then withdraws the report. The release agent saves the messages individually. The staging agent has exactly the same events. A third record combines both messages into one commit. All three finish with the same snapshot. Only the release agent's record can answer the reviewer's question about a conflict during that release.

Run from the checkout with PremiseWire installed. Open `journal.html` and try all three records in each transfer mode.

```sh
python3 -m examples.journal_demo > journal.html
```

## Two parties and two pins

The **receiver** is the service whose published decisions we want to check. The **reviewer** holds a copy of the receiver's journal. Give each receiver a stable, unique name matching `[a-z][a-z0-9_-]{0,47}`. Start a new name if it intentionally resets its history.

A journal pin covers the receiver, policy, events, group endings and any gaps in recording. The starting pin identifies the last position the reviewer has saved. The target pin identifies the history it expects after applying an update. Both are lowercase, 64-character hexadecimal strings in the CLI and API. An ordinary snapshot digest omits the receiver and grouping and cannot be used in place of either pin.

The host must authenticate the source of the target pin independently of the update, bind the receiver name and policy, authorize its writers and check freshness. A digest is neither a signature nor proof that a person saw a decision. A producer choosing both an update and an untrusted target can describe any consistent history. A stale target can authorize a stale view. Use a trusted control channel for the latest pin and protect the reviewer's database.

## Try a release review

The fixture files stand in for the receiver's trusted records. The reviewer starts with a new, dedicated SQLite file. Only the policy declarations in the reviewer's first `.pw` argument are used. The initial events arrive in the first update. The second transfer starts at the saved pin.

```sh
dir=examples/journal
db="$(mktemp -d)/release.db"
first=$(premisewire journal pin release "$dir/before.pw" "$dir/before.json")
last=$(premisewire journal pin release "$dir/after.pw" "$dir/after.json")

premisewire journal send release "$dir/before.pw" "$dir/before.json" |
  premisewire journal apply release "$dir/before.pw" "$db" - --target "$first"
premisewire journal send release "$dir/after.pw" "$dir/after.json" --since "$first" |
  premisewire journal apply release "$dir/before.pw" "$db" - --target "$last"
premisewire journal show release "$dir/before.pw" "$db" release.ready \
  --since "$first" --target "$last"
```

The first two commands in the pipeline pairs send binary data. Each `apply` prints the saved pin and snapshot after commit. A lost reply is recoverable by repeating the same delivery. The final [visibility report](visibility.md) starts supported, becomes conflicted, then returns to supported. Use the last command again after a restart. It opens the database read-only and refuses a different target.

When the reviewer already has the exact closing event history, the sender can omit all evidence text. Run this in the same shell. The store already holds the target, so this also tests a retry. Replacing `after.json` with `together.json` should fail, even though the events still match.

```sh
premisewire journal send release "$dir/after.pw" "$dir/after.json" --since "$first" --cached |
  premisewire journal apply release "$dir/before.pw" "$db" - --target "$last" --cache "$dir/after.pw"
```

| Transfer | Update bytes | When to choose it |
| --- | ---: | --- |
| Full PWJ1 | 252 | A new reviewer with an empty journal |
| Incremental PWJ1 | 127 | The reviewer has the starting pin and needs the new evidence |
| Cached PWC1 | 38 | The reviewer also holds every closing event |
| PWC1 plus a full PWB1 cache fill | 334 | A cache miss in this example costs more than a full resend |

These sizes include the starting pin. Add 32 bytes for an independently delivered binary target, or 64 for its hex representation. Requests, authorization, replies and transport are separate. PWC1 still exposes writer activity and group boundaries. Both the cache and the persistent reviewer store hold evidence text. The [study](../experiments/journal/RESULTS.md) compares repeated transfers, storage assumptions and local computation.

## Publish from an existing replica

`Replica.journal(receiver)` reads saved events and boundaries in one transaction. Here the first two messages are saved together and the lab messages separately. The publisher's opening pin therefore differs from the CLI fixture's two opening commits.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from premisewire import JournalStore, Replica, pack, parse

policy, events = parse(Path("examples/journal/after.pw").read_text())
with TemporaryDirectory() as root:
    publisher = Replica(Path(root) / "publisher.db", policy)
    reviewer = JournalStore(Path(root) / "review.db", policy, "release")
    publisher.receive(pack(policy, events[:2]), writers=list(policy.sources))
    initial = publisher.journal("release")
    saved = reviewer.apply(initial.update(), target=initial.pin)
    for n in (3, 4):
        publisher.receive(pack(policy, events[:n]), writers=list(policy.sources))
    current = publisher.journal("release")
    wire = current.update(saved.pin)
    checked = reviewer.apply(wire, target=current.pin)
    print(checked.visibility("release.ready", since=saved.pin)["findings"]["conflict"])
    assert reviewer.read().pin == current.pin
```

Expect `yes`. For a different event store use `Journal(policy, receiver, events, boundaries=groups)`. Groups cover the entire history from empty, following the [commit and gap rules](visibility.md). Use `Journal(policy, receiver)` to start empty. `apply` on an in-memory journal returns a new checked journal or the same object for a verified retry. Save the result before acknowledging. Only PWC1 accepts a cache. Supply the exact closing events as a list or tuple in any order preserving each writer's sequence, or [reuse a checked journal](journal-cache.md). The command line can read a second journal through `--cache-store RECEIVER DATABASE`. All forms reject extra, missing or divergent records.

`pins` includes the empty pin followed by one pin per group. `events` lists events in publication order, sorted by writer then numeric sequence inside a group. `boundaries` returns a copy. The `since` argument to `update` and `visibility` defaults to empty. No pin exists inside a group. A gap preserves its endpoints and explicitly leaves the internal publication history unresolved. If the publisher loses an earlier boundary, an existing reviewer's pin may no longer exist there. Stop, inspect the discrepancy and use a separate empty store for a newly authorized history. Never silently replace an existing prefix.

`JournalStore` serializes competing writers and appends only new groups in a transaction. The ordinary read and update methods reconstruct and check stored history each time. A [running session](journal-session.md) can reuse the checked prefix across several updates. Even cached transfers save full local evidence for later replay. A writable reviewer can recover an interrupted SQLite transaction on its next read. If a crash leaves SQLite needing rollback, a strictly read-only reader can fail until a writable opener performs recovery. Back up the database and retain an independent latest pin to detect rollback or replacement.

## Format for other implementations

The [Node.js reader and writer](../integrations/node/journal.md) implement the same format. Both parties start with a validated policy. Hash inputs use canonical UTF-8 JSON arrays and SHA-256. Snapshot means the standard digest of the policy and per-writer cursor.

1. The empty pin hashes `["premisewire/journal/1", receiver, empty_snapshot]`.
2. Each complete group advances the pin by hashing `[prior_pin, kind, sorted_event_ids, snapshot_after_group]`. Kind is `commit` or `gap`. Sort by writer name and numeric sequence. Include every event exactly once.
3. Begin the frame with ASCII `PWJ1` or `PWC1` and the 32 raw bytes of the starting pin. There is no target field. Read rows to the end of the frame.
4. The low five bits of each control byte select the next event of a writer by zero-based index in the sorted source names. Set bit 7 on the final row in a group. Bit 6 marks a gap and may appear only with bit 7. Bit 5 is reserved and must be zero. Writer indexes cannot decrease inside a group.
5. PWJ1 follows each control with a PWB1 row. Two unsigned 16-bit big-endian integers hold the code and evidence byte count, followed by 1–2,048 bytes of strict UTF-8 evidence. Assertions use the zero-based index in the writer's sorted atoms with `0x80` for a negative literal. A withdrawal uses `0x8000` plus the earlier sequence number. Normal event validation applies. PWC1 contains only control bytes and consumes the corresponding events from the cache.
6. Require the current starting pin and the independently expected final pin. A retry for an already saved target must equal the canonical transfer from the stated earlier pin to that target. Reject obsolete targets, partial groups, invalid caches and histories over 2,048 events. An unchanged update has a header only. The frame limit is 8 MiB.
