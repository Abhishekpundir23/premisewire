# Keep a delayed pass from hiding a failed rerun

A release reviewer sees a pass, then a failure. A retry delivers the old pass again. The observer checks the history behind the message before updating the evidence that [tracked workers](tracked.md) rely on.

## Replay nine deliveries

From the checkout, run the command below and open `observer.html` locally. Select the third delivery to see the late pass. Select the seventh to see why the same mistake can hide an outage. Open the collector log to inspect what arrived. The replay uses synthetic data and needs Python 3.11 or later to generate the file.

```sh
PYTHONPATH=src python3 -m examples.observer_demo > observer.html
```

## Choose the authority first

Use a trusted collector for one repository, workflow, run ID, commit and set of required job names. Record [validated captures](reruns.md) serially at collection time. Each message contains the complete history from the opening capture up to a particular observation. We call this portion a **prefix**. Every prefix has its own digest.

The collector supplies the case and expected digest to the host through a separate trusted channel. Keep this authority away from the agent. The digest detects a different history. Anyone can compute a digest, so copying one from an incoming packet would let the sender choose the history.

An attempt number can distinguish reruns. It cannot order all observations within one attempt. Never sort a notification queue by arrival, timestamp or number of completed jobs to manufacture a collection history. If the source cannot provide an order, do not publish a guessed one.

## Try the command line

Install PremiseWire and run from the checkout. The two fixture digests below were computed in advance. Each appears independently of the incoming file. The second delivery is older. The case stays at revision 2.

```sh
set -eu
folder="$(mktemp -d)"
db="$folder/review.db"
a=examples/rerun/before.json
b=examples/rerun/after.json
first=ae5f8d2994af23356c19fb2df5fc08303752cdde1cf3dfd42f5199c9830f7775
second=3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377

premisewire observer build --case parcel "$a" > "$folder/one"
premisewire observer build --case parcel "$a" "$b" > "$folder/two"
premisewire tracked init "$db"
premisewire observer apply "$db" "$folder/two" --case parcel --expected "$second"
premisewire observer apply "$db" "$folder/one" --case parcel --expected "$first"
premisewire observer apply "$db" "$folder/two" --case parcel --expected "$second"
premisewire observer head "$db" --case parcel
```

`apply` prints the committed head, including its history digest, and one outcome. Both `build` and `apply` accept a single `-` for standard input. An outage sample is a file containing JSON `null`. An unreadable file, empty file or malformed capture is an error and leaves the head unchanged.

| Outcome | What happened | Effect on an open question |
| --- | --- | --- |
| `advanced` | A first publication or longer matching history committed | A question bound to an older revision needs fresh confirmation |
| `delayed` | Every position matched the start of the longer stored history | No change |
| `duplicate` | The whole history already matched | No change |
| Error, exit 2 | Invalid evidence, wrong pin, conflicting history or storage failure | No new publication established. Check the current head before proceeding |

All three successful outcomes exit 0. Use the returned revision and fingerprint to [issue a tracked question](tracked.md#try-the-operator-commands) with the relevant captures. If the fingerprint is null, wait for recovery. Keep an independent freshness reader for the final answer. A newer local publication wins if it commits before that answer.

## Restore after an outage

This example simulates authorized digests with fixed values. The collector reports an outage and then observes the same checks again. Revision 4 has a different history from revision 2 even though their final fingerprints match. The intervening packet can be lost without losing the outage record.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from premisewire.observer import RunObserver, build_feed
from premisewire.protocol import decode
from premisewire.tracked import TrackedTurnStore

a, b = (decode(Path(f"examples/rerun/{name}.json").read_bytes())
        for name in ("before", "after"))
opening = build_feed(case_id="parcel", samples=[a, b])
restored = build_feed(case_id="parcel", samples=[a, b, None, b])
with TemporaryDirectory() as folder:
    db = Path(folder) / "desk.db"
    TrackedTurnStore.create(db)
    observer = RunObserver(db)
    first = observer.apply(opening, case_id="parcel",
        expected="3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377")
    final = observer.apply(restored, case_id="parcel",
        expected="c0b512682c7970fe91a511ba4642f4cfb04dc2e0c18c2ddfd23ebee9909e8d69")
    assert first["fingerprint"] == final["fingerprint"]
    assert final["revision"] == RunObserver(db).head(case_id="parcel")["revision"] == 4
```

## What a receiver checks

1. Recompute each capture, receipt and fingerprint from its selected job observations. Match the case and authorized digest. Require a real opening capture. A subsequent null sample marks an explicit outage.
2. Compare each available capture with the previous available one, including across outages. Enforce the [GitHub comparison rules](reruns.md). The attempt may advance or skip numbers. A known job ID cannot be reused in another attempt, including a nonadjacent one. An identical adjacent poll or outage collapses to one position.
3. Compare all shared positions under the same SQLite writer lock used for worker decisions. Reject a different position even when the two histories end with identical evidence. Only the last sample becomes visible. Missing intermediate deliveries can be recovered from that history.
4. Save the fingerprint sequence, outage markers and digest alongside the new head in one transaction. A crash before commit leaves the earlier head. If the acknowledgement is lost, retry the same authorized packet. Keep the actual captures at the collector for future replay.

The format is `premisewire/run-feed/1`. The canonical JSON object contains exactly `format`, `case`, `samples` and `digest`. Its lowercase SHA-256 digest covers the canonical UTF-8 array `[format, case, pins]` where each pin is a capture fingerprint or null, in normalized source order. Revision numbers start at one. The final revision equals the length of the normalized array. The wire permits one optional trailing LF. The [Node.js reader and writer](../integrations/node/README.md#verify-a-run-history) use the same representation.

## After the first delivery

Save a verified feed locally and return the exact `observer head` object. The collector can then [send only the missing observations](feed-delta.md). The complete feed remains the reference for comparison and recovery.

When only a few jobs change, [send a run patch](run-patch.md) to reconstruct the same observations with fewer job rows. The receiver can report an intervening failure even if the final verdict matches its earlier one.

Save the head associated with a confirmed answer to [check later whether that note still holds](recheck.md). A later head cannot establish what the original reviewer saw.

## Operational limits

- Use a new case in a local v2 tracked store. The first accepted feed adds an observer table and a trigger to this file. Manual publication and observer publication cannot take over each other's cases. Other cases and existing worker interfaces stay unchanged. V1 files are never upgraded.
- Use job names that every collector and receiver considers printable. Runtimes ship different Unicode tables. For example, a name containing U+1FAE8 passed on Python 3.14 and Node.js 26 but was rejected on Python 3.11. The receiver leaves the existing head in place.
- Collection accepts 1–256 samples per input, before removing repeats. Combined CLI input is limited to 8 MiB. The canonical feed including one LF must also fit in 8 MiB. Use this for short offline histories. Replaying every prefix repeatedly sends earlier captures. Stop using the case if the collector cannot cover its next update.
- A conflict leaves the last accepted history in place. Stop issuing questions for that case and reconcile the source independently. If the accepted branch is wrong, retire that case, revoke outstanding requests and initialize a new one from a verified history. There is no automatic selection between contradictory authorized branches.
- A successful check establishes agreement with the supplied captures. It cannot reveal an update missed by both the collector and the freshness reader. An outage must itself be observed and published. There is no background polling, timeout for silence, deployment action or withdrawal of an answer that has already committed.

See the [delivery comparison](../experiments/observer/RESULTS.md) and [process tests](../tests/test_observer_workers.py) for measured behavior.
