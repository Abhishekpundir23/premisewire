# PremiseWire protocol v1

A session has a pinned policy and an append-only log for each agent. Replicas can exchange JSON over an existing transport. The policy is distributed separately under the operator's control. Run a new session when the subject, permissions or rules change.

## Source grammar

```text
document  = "wire 1" session NL declaration+ event*
source    = "source" agent atom+
rule      = "rule" id literal "<-" literal ("&" literal)*
event     = agent ":" seq ("+" literal | "-" agent ":" seq) json-string
literal   = ["!"] atom
```

Each declaration is a source or rule on its own line. Separate fields and rule operators with whitespace. Never insert spaces inside a signed literal or an event ID. Empty lines and lines beginning with `#` after trimming are ignored. Evidence uses a single JSON string on the same line. Session names and atoms match `[a-z][a-z0-9_-]*(\.[a-z0-9_-]+)*` with at most 64 ASCII characters. Agent names and rule IDs match `[a-z][a-z0-9_-]{0,47}`. Names within each category must be unique. Sequence numbers are decimal integers starting at one with no gaps or leading zeros.

A source lists the input atoms the agent may assert with either sign. Retractions must name a still-active earlier assertion by that same source. Correct a claim by retracting its ID and adding a new observation. Distinct observations from one agent can disagree. A derived atom cannot be an input. Every premise must be declared as an input or defined by a rule. Cycles, repeated premises and empty bodies are invalid.

Limits per case are 1–32 writers, 128 distinct atoms, 128 rules, 16 distinct premises per rule and 2,048 events. UTF-8 documents and decoded packet inputs are limited to 8 MiB each. An evidence label must be nonblank and at most 512 Unicode code points. The implementation rejects C0/C1 controls, surrogate code points, U+2028–202E and U+2066–2069. Store a stable reference to a private artifact instead of copying sensitive contents. Retractions preserve original labels in history.

## Encoding and commitments

Define H(x) as lowercase hexadecimal SHA-256 over the UTF-8 bytes of compact JSON. Sort object keys lexicographically. All protocol keys are ASCII. Emit Unicode directly without normalization or ASCII escaping. Escape double quotes and backslashes in strings. Use no optional whitespace. Duplicate JSON keys, floats, nonfinite values and invalid UTF-8 are rejected. Only integers appear in numeric fields. Examples use the Python `canonical` function.

1. The policy ID is H([`"premisewire/1"`, session, sources, rules]). The source map has sorted atom lists. Each rule is [id, head, sorted body]. Sort the list of rules by ID.
2. An event contains exactly `agent`, `seq`, `kind`, `value`, `evidence` and `prev`. Kind is `assert` with a signed literal, or `retract` with an event ID. The first `prev` equals the policy ID. Later values equal H(previous event for this agent).
3. A cursor maps each nonempty writer to [last sequence, H(last event)]. A complete history digest is H([policy ID, cursor]). It commits to each stream's order, independent of interleaving between streams.
4. A packet contains exactly `format` equal to `premisewire/1`, `policy` equal to the pinned ID, `base` containing a shared cursor, `events` containing all subsequent rows and `digest` describing the sender's complete view. The reference producer sorts rows by writer and numeric sequence. Order across writers is immaterial. Preserve order within each writer.

The receiver checks the base against its own history, reconstructs the sender's view and verifies the complete digest. Identical overlap is a no-op. A different event at a known ID, unrecognized policy, gap, invalid retraction or unauthorized new writer rejects the batch. Local events outside the sender's view survive. A stale packet cannot roll back a replica. The receiver's merged digest can differ from the sender's. Two equivalent merged replicas can have different intermediate arrival histories when replayed with `--step`.

When both sides have advanced independently, use their last mutually acknowledged prefix per writer. A cursor with unknown or divergent entries is rejected. Use an empty base for a full transfer. If two processes wrote different events to the same stream position, investigate and reconcile in a new session. The runtime never selects one side on timestamp alone.

## Incremental transfer

```sh
premisewire example > review.pw
premisewire cursor review.pw --step 3 > base.json
premisewire send review.pw --step 4 --since base.json > correction.json
premisewire receipt review.pw release.ready --step 3 > old.json
premisewire verify review.pw release.ready old.json --step 4
```

The last command exits 1 because the evidence changed. Code 0 means current and 2 means invalid input. `ask` always reports the verdict in JSON. Its process status indicates successful evaluation. To apply a packet use `premisewire merge local.pw correction.json --writer qa > next.pw` where the local file has the same policy and at least the acknowledged history. Repeat `--writer` for additional authorized writers. Use distinct input and output files.

## Receipts and persistence

A `premisewire/receipt/1` object contains `format`, `policy`, `goal`, `status` and `facts`. The facts map records H([event ID, literal, evidence]) for each active assertion in the transitive dependencies of the goal, including alternate and opposing paths. Event chain pointers are deliberately excluded. Compare a trusted prior receipt only with the same policy and goal. A previously valid receipt can become current again after intervening claims are withdrawn. To reject any intervening history use the full digest.

`Replica(path, policy)` pins the policy to one SQLite file. Each record or receive operation uses a single writer transaction and revalidates existing rows. The optional `expected` digest on `record` prevents committing against a changed view. A receive operation requires an explicit list of authorized writers. The lower-level `load_packet` helper assumes a trusted caller if `writers` is omitted. Always bind this list to the actual sender before accepting external data.

History replay is linear in session size before evaluation. The store rechecks the full log and is intended for small independent sessions on local disk. SQLite durability follows host configuration. There is no clock, automatic expiry, garbage collection, proof of delivery, identity signature, or guarantee that conflicting information has already arrived.

## Binary frames

PWB1 is an optional encoding for the same policy, log and cursor. The JSON packet remains the default. In Python use `pack(policy, events, since=None)` to return bytes. Pass the bytes to `load_packet` or `Replica.receive` with the same writer restrictions as JSON. A [Node.js writer](../integrations/node/README.md) produces identical bytes when configured with the complete source mapping.

```sh
premisewire example > review.pw
premisewire send review.pw --step 4 --binary > snapshot.pwb
premisewire cursor review.pw --step 4 > checkpoint.json
premisewire send review.pw --step 5 --since checkpoint.json --binary > correction.pwb
```

For a receiver that has the same session and the first four events, use `premisewire merge local.pw correction.pwb --writer qa > updated.pw`. The CLI also accepts binary packets through stdin using `-` as the packet path. Each file or pipe contains exactly one frame. Frame headers do not provide network framing or authentication.

All integers are unsigned, most significant byte first. All indexes start at zero.

| Field in transmission order | Size | Meaning |
| --- | ---: | --- |
| Magic | 4 | ASCII PWB1 |
| Policy | 32 | Raw SHA-256 of the pinned policy |
| Digest | 32 | Raw SHA-256 history digest for the sender view |
| Group count | 1 | Number of nonempty writer histories |
| Writer index | 1 | Index in all policy writer names sorted by ASCII |
| Checkpoint sequence | 2 | Last acknowledged sequence, zero for no prior events |
| Checkpoint tip | 32 or 0 | Raw event hash present only for a nonzero checkpoint |
| Row count | 2 | Number of events after this writer's checkpoint |
| Row code | 2 | Assertion or retraction as described below |
| Label size | 2 | UTF-8 byte length of evidence, 1–2,048 bytes |
| Label | variable | UTF-8 evidence under the same 512-code-point limit |

Repeat code, label size and label for each row. Repeat writer index through rows for each group. Include a writer once whenever its checkpoint or row count is nonzero, in strictly increasing index order. Writers with no history are omitted. A frame with no groups is 69 bytes.

An assertion code stores the index of its atom in that writer's sorted permission list in bits 0–6. Bit 7 denotes explicit negation. Bits 8–15 must be zero. For a retraction set bit 15 and put the earlier target sequence in bits 0–14. The writer must own the target. A group starts immediately after its checkpoint. Sequence numbers and previous hashes are implicit and reconstructed in order.

The decoder rejects noncanonical groups, oversized histories, invalid codes, truncated frames, invalid UTF-8 and trailing data. Reconstructed events go through the ordinary permission, prefix, fork, retraction and digest checks. See the [fixed byte vector](../tests/test_binary.py) and [measured transport tradeoffs](transport-results.md).

## Acknowledged delivery

Use this optional layer between persistent Python replicas when a writer has to recover after an interrupted transfer. The receiver can also hold observations from other writers. It acknowledges the specific incoming delivery, since its own merged history can differ from the sender's.

The sender needs one stable local peer name for every destination. A peer name matches `[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}`. The host binds it to the actual destination. Keep the SQLite database on durable local storage. Opening an existing 0.2 replica adds a delivery table without changing session data or event history.

### One transfer

1. Use `sender.retry(peer) or sender.prepare(peer)`. A result of `None` means the sender has nothing outstanding for this peer. Each new offer starts at its last confirmed prefix and persists the offered cursor and a unique ID before returning the bytes.
2. Deliver the bytes to `receiver.receive_ack(data, writers=authorized_writers)`. It checks the policy, histories, writer permissions and complete digest, then commits before returning the acknowledgment. The receiving application supplies the permitted writers based on authenticated sender identity. A duplicate delivery commits no duplicate events and returns the same acknowledgment.
3. Send the reply back to `sender.confirm(peer, ack)`. It returns true only when it advances to the pending checkpoint. A stale or duplicate acknowledgment returns false. A misshapen acknowledgment raises `WireError`. A concurrent append stays pending for the next transfer. No network request holds a database transaction open.

An acknowledgment covers durable ingestion. It says nothing about whether the receiving application acted on the evidence. It provides no sender identity or proof against a dishonest peer. The host must handle authenticated transport, timeouts, backoff and transfer framing.

### Retries and resets

| Situation | Action |
| --- | --- |
| Timeout or restart | Call `retry(peer)` to regenerate the outstanding bytes, even if later rows exist. A committed but unacknowledged frame can be redelivered. |
| Replace a pending offer with new observations | Call `prepare(peer)` directly. It includes all unseen rows from the last confirmed prefix. If the target advanced, the previous reply no longer matches. |
| Restored or replaced destination | Call `prepare(peer, full=True)` once, then `retry(peer)` on timeout. The sender clears the old checkpoint and assigns a fresh ID even for identical evidence. |
| Divergence at an existing event ID | Investigate the two histories. A full replay cannot overwrite a fork. |
| Old decision while a correction is in transit | Use `receiver.snapshot(require=announced_cursor)` when an authoritative writer has supplied a lower bound through a separate channel. |

Use one delivery loop per peer. Continually replacing pending offers during high write volume can prevent any one reply from being accepted. An interrupted database commit leaves either the previous state or the new one. Restoring an older sender backup also restores its old delivery state. Reconcile writer history and reset the affected peers before resuming traffic after a rollback.

### Reading at a known checkpoint

The optional `require` argument accepts a cursor under the pinned policy. A read checks sequence numbers and hashes for every listed source in the same transaction that reads the events. It accepts additional events. An unavailable prefix, a divergent prefix or a malformed cursor raises `WireError`. A missing source in the cursor imposes no condition on that source. Obtaining fresh, complete progress information from all required writers remains the caller's responsibility. An unqualified local receipt cannot detect unseen events.

### Wire format

The delivery contains four ASCII bytes `PWD1`, a fresh 16-byte random delivery ID and one complete [PWB1 frame](#binary-frames). The acknowledgment is the raw 32-byte SHA-256 of the entire delivery, including the ID. Different peers and forced resyncs get independent IDs. The receiver needs no extra acknowledgment log because the writer histories already enforce idempotence. Plain PWB1 and JSON packets still use `receive` or `load_packet`. Only `receive_ack` takes the PWD1 envelope.

The [demo](../examples/relay.py) exercises both a missing correction and a lost acknowledgment. The [measurement report](recovery-results.md) compares application bytes and CPU costs. A [separate process test](../tests/test_delivery_process.py) interrupts the receiver during an insert and immediately after commit.
