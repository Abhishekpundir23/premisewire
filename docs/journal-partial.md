# Should a reviewer ask for missing evidence?

A release reviewer needs the result of a security scan. A second local service already has a failed checkout test and its correction. The reviewer could ask the sender for just the scan and the exact sequence of saves. Describing the records already on hand also costs bytes.

**Keep sending inline for small updates.** Without compression in the [checkout replay](../examples/journal_partial_demo.py), using the local build history cost 279 bytes either way. Inline cost 1,055 bytes with long build logs and only 95 bytes with short notes. The same transfer choice can save 776 bytes or waste 184. With optional gzip per message on the test machine, the long inline example dropped to 249 bytes, below the 279-byte inventory route.

For the installed APIs and a durable example, see [reuse a checked writer history](journal-prefix.md). This earlier tool still compares raw bytes.

## Try the decision

From the private checkout with the package installed, run the following commands.

```sh
python3 -m examples.journal_partial_demo > checkout.html
python3 -m examples.journal_partial_demo --json > checkout.json
```

Open `checkout.html` offline. Compare notes and logs, then choose a competing build. The sender refuses the competing writer history. A separately authorized inline response can still deliver the approved history. Repeat the response to check whether it creates an extra save.

## Measure a pair of SQLite stores

This [local experiment](../experiments/journal_partial/compare.py) reads two existing journals. It reconstructs a transfer in memory and checks its result and an exact retry against inline delivery. The comparison prints uncompressed sizes and a recommendation without printing evidence, event IDs, inventories or pins.

The example creates disposable databases first. Production callers must obtain trusted pins independently and authorize the local reader for both journals. The comparison opens the two stores read-only and checks both snapshots against the supplied pins.

```sh
d=$(mktemp -d)
ex=examples/journal
target=$(premisewire journal pin release "$ex/after.pw" "$ex/after.json")
mirror=$(premisewire journal pin archive "$ex/before.pw" "$ex/before.json")
premisewire journal send release "$ex/after.pw" "$ex/after.json" |
  premisewire journal apply release "$ex/after.pw" "$d/review.db" - --target "$target" >/dev/null
premisewire journal send archive "$ex/before.pw" "$ex/before.json" |
  premisewire journal apply archive "$ex/after.pw" "$d/other.db" - --target "$mirror" >/dev/null

python3 -m experiments.journal_partial.compare "$ex/after.pw" release "$d/review.db" \
  --target "$target" --cache-store archive "$d/other.db" --cache-target "$mirror"
```

The first delivery costs 252 bytes inline and 436 bytes with partial evidence. The latter includes 159 for the inventory, 40 for the publications and 237 for the missing evidence packet. The estimate is negative, so `would_request` is false. With one identical retry the totals are 504 and 713. The requester keeps the original local snapshot for the retry. An incompatible pair fails the comparison.

Use `--since PIN` to measure a suffix starting at a known earlier pin in the reviewer's closing store. Omit it to start from the empty reviewer. Choose a local cache snapshot that would actually have been available at the time. The comparison cannot infer when a separate service acquired its records. Account for any cost of creating or maintaining that cache separately.

## What each side checks

This prototype lives in the checkout. The [Python experiment](../experiments/journal_partial/__init__.py) and [Node.js peer](../experiments/journal_partial/peer.mjs) use existing encodings. No installed journal command or wire format changes.

1. The receiver compares the last common writer tip of each local history with its saved opening. Even a shorter competing chain must be refused. It sends canonical [cursor](../src/premisewire/protocol.py) JSON for writers that advance the opening. A tip contains a sequence number and digest. The request is bounded to 8,192 bytes.
2. The sender checks that the opening belongs to the approved receiver history and every advertised tip is a genuine advance on that same writer chain. A valid but stale prefix can still help. An incompatible or future tip is refused.
3. The sender transmits a [PWC1 frame](journal.md#format-for-other-implementations) describing all new publications. If any evidence is missing, it also sends an existing [PWB1 packet](../src/premisewire/binary.py) starting from the union of the opening and advertised tips. The host preserves those message boundaries.
4. The receiver checks the exact evidence, grouping and destination pin. It accepts both parts together or keeps its previous journal. The second desk's publication history has no authority here. The host must retain the original opening, local snapshot and target for retries. The reader checks the canonical bytes for those inputs. It cannot tell whether a different valid exchange took place earlier if the host replaces those inputs. The new journal is in memory. A host must separately arrange durable storage and acknowledgment.

The host must authenticate participants, bind each request to an opening, authorize access by writer and supply the trusted destination pin. A cursor reveals which writers have advanced. Check permission before disclosing it. A refused exchange gives no permission to request alternative evidence or change the target.

## Estimate before sending

The two journal frames have identical header and control sizes. For each new event already available locally, count four row bytes plus its UTF-8 evidence length. Subtract the inventory length, 69 bytes for the PWB1 header, five per declared writer and 32 per writer with a known starting tip after merging.

That gives `minimum_saving`, a conservative lower bound on first-delivery payload savings **if the sender accepts the inventory**. Some writers may have no events. A complete cache needs no second packet. Either can make actual savings larger. A nonpositive estimate can therefore miss a useful request. A fork can cost the entire request before a separate fallback. Retries, network delay, transport envelopes, authorization and CPU are outside the bound.

The estimate can be wrong under compression. See the [paired measurements](../experiments/journal_partial/RESULTS.md) before choosing a policy. If the exact closing cache is known in advance, use [checked journal reuse](journal-cache.md) directly without this negotiation.
