# What if a failing attempt arrives after the passing rerun?

In `rerun-312`, attempt 3 passes. A worker then receives attempt 1 and finally the failure from attempt 2. Publishing in arrival order leaves the reviewer looking at a failed build. The [run observer](../../src/premisewire/observer.py) and a conventional highest-position check both keep the passing rerun. Only its new receipt is current.

Across **31 delivery schedules**, the observer and the highest-position check agreed on every publication, turn outcome and final answer. Both still gave a wrong answer twice when a passing rerun went unseen.

## Delivery results

Each method starts at position 1. The same 89 subsequent deliveries include 45 that establish a new highest position. A reversal moves a receiver to an earlier position than it held immediately before delivery. A blocked advance means the receiver saw a new highest position and failed to adopt it immediately. A receiver is behind whenever it holds a position below the highest delivered so far.

| Method | Reversals | Blocked advances | Behind after delivery | Schedules ending behind | Questions needing another turn |
| --- | ---: | ---: | ---: | ---: | ---: |
| Last arrival | 28 | 0 | 33 | 20 | 73 |
| Wait for every packet | 0 | 15 | 20 | 2 | 40 |
| Highest trusted position | 0 | 0 | 0 | 0 | 42 |
| Run observer | 0 | 0 | 0 | 0 | 42 |

Before each delivery, the [replay](./__init__.py) asks a fresh question if the current publication is available. It confirms both the status and whether the receipt from position 1 is still current. Each method issued 85 questions through the real [tracked store](../../docs/tracked.md). Four deliveries per method began during an outage. A superseded or unavailable response counts as needing another turn. The replay does not submit a replacement. Of the last-arrival retries, 23 discarded a question that had been current immediately before an older packet arrived (`avoidable_reasks`).

The highest-position check and observer accepted all 45 advances. Three advances restored availability after a published outage, so only 42 displaced a live question. Waiting for every packet needed fewer retries because the receiver sometimes continued answering against older evidence.

## Final answers against the scripted source

A separate read after each schedule asks for both fields again when possible. Its freshness reader reports the method's locally available capture, simulating a reader with no independent news. We compare this answer with the scripted final source, including any change unseen by the collector. This is stricter than comparing with the latest delivered position.

| Method | Ended below the final source position | Wrong answers | Unavailable | Correct answers |
| --- | ---: | ---: | ---: | ---: |
| Last arrival | 21 | 17 | 2 | 12 |
| Wait for every packet | 4 | 4 | 0 | 27 |
| Highest trusted position | 2 | 2 | 0 | 29 |
| Run observer | 2 | 2 | 0 | 29 |

A position mismatch can leave both requested fields unchanged. In `outage-321`, arrival order ends at the opening capture. The correct publication is the recovery at position 3 with the same fingerprint. A question spanning that outage still needs a fresh confirmation.

## What each receiver knows

- **Arrival** assigns a new local revision to each packet different from the one currently held. An adjacent duplicate has no effect.
- **Contiguous** buffers trusted positions and waits for a separate delivery of each missing position. In `gap-31`, it waits forever for packet 2, even though packet 3 covers the full history.
- **Ranked** uses the greatest trusted source position received. The script gives it that position directly. This is a strong, simple control when reliable ordering is already available.
- **Observer** verifies an authorized prefix of captures, with a digest supplied separately by the simulated collector, then publishes its last sample. An older matching prefix leaves the head unchanged. The controls receive the same authorized positions and samples. All packets here are compatible. The study does not measure the cost of validating or transporting full histories.

The [synthetic histories](../../src/premisewire/pilot_demo.py) include progress within one attempt (run 03), a passing run with a failed and then passing rerun (08), a changed receipt on a passing run (02), an outage and restoration of the same capture (02), and a repeated poll plus duplicate delivery (01). We also drop the middle delivery of run 08 and hide the final rerun of run 02 entirely. Each set uses every distinct permutation of its selected packets. A repeat poll is coalesced before numbering.

In both `hidden` schedules the collector never receives position 3. All methods incorrectly say the opening receipt is still current. A complete prefix can cover missing deliveries. It cannot reveal a source change absent from the collector and the reader. These counts describe scripted interleavings in one process. They cannot estimate production error rates or reviewer time.

## Replay offline

Run from the checkout with Python 3.11 or later.

```sh
PYTHONPATH=src python3 -m experiments.observer
PYTHONPATH=src python3 -m experiments.observer --details > observer.json
```

The detailed JSON records each normalized source, delivery order, held source positions (`heads`), pre-delivery question outcomes (`turns`) and final answer. A null turn means the case was unavailable before that delivery. A null answer means the final read could not start. SHA-256 including the final LF is `817456b6252431d38c1f7e6c6a2af34629f4154d0105969e2689e897e383d8cd`.
