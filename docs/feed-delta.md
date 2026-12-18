# Send missing observations to a release reviewer

A release assistant has a verified history through revision 2. A third observation arrives. The collector can send just the new observation and two digests. The receiver reconstructs the full history from its saved copy and checks that it agrees with the published evidence before updating a question.

For a receiver that already checks [run patches](run-patch.md), compare [sending changed job rows](../experiments/renewals/COST.md) with transferring a complete capture for each new revision.

## Try the cost comparison

Run this command from the checkout with Python 3.11 or later. Open `transfer.html` locally. Move the slider from one to 64 attempts, compare raw and compressed messages, then select **Lost receiver** to see the cost of a retry.

```sh
PYTHONPATH=src python3 -m experiments.feed_delta.explorer > transfer.html
```

The [measurement](../experiments/feed_delta/RESULTS.md) includes the sender's packets, replies and recovery traffic. In the short compressed schedules, almost all the savings went into larger acknowledgements. The strongest case for this approach is a longer history held by a stable receiver. The next steps work without a network or account.

## Transfer the second observation

Install PremiseWire. In the checkout, use these two trusted fixture digests. In practice, the collector must provide each expected digest separately through a trusted channel. Never take it from the delivered message.

```sh
set -eu
d="$(mktemp -d)"
db="$d/desk.db"
a=examples/rerun/before.json
b=examples/rerun/after.json
first=ae5f8d2994af23356c19fb2df5fc08303752cdde1cf3dfd42f5199c9830f7775
second=3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377

premisewire observer build --case parcel "$a" > "$d/first"
premisewire observer build --case parcel "$a" "$b" > "$d/target"
premisewire tracked init "$db"
premisewire observer apply "$db" "$d/first" --case parcel --expected "$first"
premisewire observer head "$db" --case parcel > "$d/ack"
premisewire observer delta "$d/target" --case parcel --since "$d/ack" > "$d/change"
premisewire observer restore "$d/change" --case parcel --base "$d/first" \
  --expected "$second" > "$d/candidate"
cmp "$d/candidate" "$d/target"
premisewire observer apply-delta "$db" "$d/change" --case parcel \
  --base "$d/first" --expected "$second"
premisewire observer head "$db" --case parcel
```

The two `advanced` outcomes publish revisions 1 and 2. The last line shows the committed head. The receiver uses only `first`, `change` and the expected digest to reconstruct `candidate`. The comparison with `target` demonstrates identical output on one machine. A remote receiver would never need that file on a successful update.

## Integrate a collector and receiver

1. The collector keeps the ordered [full feed](observer.md) for every message it may have to resend. Deliver a complete feed first. Keep a local copy at the receiver. The tracked database retains fingerprints and outage markers only.
2. After a successful publication, return the exact `observer head` object, containing `case`, `revision`, `fingerprint` and `digest`. The sender verifies all four against its own history. The result of `apply` includes an extra `outcome` field and is unsuitable as the acknowledgement.
3. Send the incremental message and supply the target digest independently. The receiver validates its own cached evidence, the shared prefix and the new observations. Both Python and [Node.js](../integrations/node/README.md#send-and-restore-a-run-delta) reconstruct the packet's target. That operation alone cannot decide whether this packet is newer than the published evidence.
4. The Python authority compares the shared history again inside the tracked store's write transaction. Use `apply_delta` for publication. Keep a reconstructed candidate under its verified digest. Use it for the next update only when it matches the committed head. A delayed packet must never replace a newer cache. A crash that loses a candidate may cost a complete retry.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from premisewire.observer import RunObserver, build_feed, feed_delta, restore_feed
from premisewire.protocol import canonical, decode
from premisewire.tracked import TrackedTurnStore

a, b = (decode(Path(f"examples/rerun/{name}.json").read_bytes())
        for name in ("before", "after"))
initial = build_feed(case_id="parcel", samples=[a])
target = build_feed(case_id="parcel", samples=[a, b])
first = "ae5f8d2994af23356c19fb2df5fc08303752cdde1cf3dfd42f5199c9830f7775"
second = "3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377"
with TemporaryDirectory() as folder:
    path = Path(folder) / "desk.db"
    TrackedTurnStore.create(path)
    receiver = RunObserver(path)
    receiver.apply(initial, case_id="parcel", expected=first)
    ack = receiver.head(case_id="parcel")
    wire = canonical(feed_delta(target, since=ack)).encode()
    options = dict(base=initial, case_id="parcel", expected=second)
    candidate = restore_feed(wire, **options)
    result = receiver.apply_delta(wire, **options)
    assert result["outcome"] == "advanced" and candidate == target
    assert RunObserver(path).apply_delta(wire, **options)["outcome"] == "duplicate"
```

## Handle trouble explicitly

| Situation | Response |
| --- | --- |
| Acknowledgement is older than the current head | If it matches the collector's prefix, resend the overlap. The receiver checks every shared position. |
| Same message after a lost reply | Retry it with the same trusted digest. A committed target returns `duplicate` or `delayed` if already superseded. |
| The receiver has too little history, in memory or in the database | Python raises `NeedFullFeed`. The CLI exits 3 with no JSON. Request a complete feed for the same independently authorized target. |
| Cache file was lost | Request the complete feed directly. An unreadable CLI file is an I/O error, exit 2. In Python an absent cache can be represented by `base=None`. |
| Receiver database was lost | The update cannot initialize a new observer. Restore a trusted current database or establish a new authority and authorized baseline. A full feed alone cannot recover earlier turn decisions or prove that a lost head was older. |
| Conflicting history, bad digest, wrong case or invalid evidence | Stop and reconcile the source. These errors raise `WireError` and exit 2. Never erase the accepted branch to make an update fit. |
| The collector publishes an outage, then records the original evidence again | Both positions remain significant. A [tracked question](tracked.md) bound to the old revision cannot be revived. |

Catch `NeedFullFeed` before its parent `WireError`. A request for a full copy makes no claim about the unverified suffix. Validate the complete response as usual. Use only one `-` for stdin per command. A receiver that lacks a trustworthy local copy can always use the complete feed.

## Wire contract

The canonical UTF-8 JSON object has exactly six keys. A single trailing LF is optional.

| Field | Meaning |
| --- | --- |
| `format` | `premisewire/run-delta/1` |
| `case` | Host-selected case matching the full feed |
| `offset` | Number of observations in the acknowledged prefix, 1 through 256 |
| `base` | Digest of that prefix using the original run-feed rules |
| `digest` | Independently authorized digest of the target full feed |
| `samples` | All normalized observations after the offset, in order. An empty array represents the same target. A null entry is an observed outage. |

The offset plus the number of supplied observations must fit the original 256-position limit. Each message including its LF and the reconstructed full feed must fit in 8 MiB. The receiver checks the entire joined history, including the last available capture before any outage and job identifiers from earlier attempts. The cache may extend past the target if all shared positions agree.

The protocol reduces bytes on the wire. It retains the full validation work and adds local cache storage. Gzip is only an experimental measurement here. Supply plain canonical JSON to the APIs. A digest cannot prove who sent an update or reveal an observation absent from every source. A host must control access to the stored histories, authenticate peers and choose the authorized target.
