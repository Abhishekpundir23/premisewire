# What if the evidence changes while an answer is waiting to commit?

A release reviewer asks whether an earlier receipt is still current. A worker checks the source and sees that it is. Then a passing rerun replaces the evidence before the worker can save its answer. The test verdict never changes.

**Checking the published revision inside the final write stopped all answers that conflicted with a published change.** A conventional per-case SQL check and the [tracked store](../../docs/tracked.md) matched across all 18 schedules. Both still returned two stale answers when neither the source check nor the publication revealed the change.

## Results

Each row replays the same 18 scripted requests. A stale answer says the receipt is current when the source at commit already invalidates it. A revision miss returns an answer after the observer has advanced the case beyond the revision bound to the question. These counts overlap. A changed publication can also invalidate the question even when the original receipt remains current.

| Method | Answers | Stale answers | Revision misses | Unrelated retries | Same-pin retries | Loads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| External observation only | 15 | 6 | 8 | 0 | 0 | 18 |
| Per-case check before the write | 12 | 4 | 5 | 0 | 0 | 16 |
| Global check inside the write | 5 | 2 | 0 | 2 | 2 | 15 |
| Per-case SQL inside the write | 7 | 2 | 0 | 0 | 2 | 16 |
| Tracked store | 7 | 2 | 0 | 0 | 2 | 16 |

A retry counts a withheld answer that would require a fresh question to proceed. The replay does not send one. Unrelated retries count holds despite an unchanged source and case revision. Same-pin retries count holds after a higher revision restores or repeats the opening fingerprint. These are conservative consequences of requiring the exact revision. A published outage is a separate reason to withhold an answer. Each load incurred one final source observation.

## Where the checks differ

The [replay](./__init__.py) uses [synthetic run 02](../../src/premisewire/pilot_demo.py). The baseline and opening captures have the same receipt. A passing rerun invalidates it. Each method gets the same canonical receipt question, confirmed reply, permission and cached opening pair. The trusted source reader supplies a fresh observation unless the script specifically models a lagging reader.

- **External** uses the original [turn store](../../docs/turns.md). It only sees the external observation. The revision miss count for this method measures what a host requiring published revisions would reject.
- **Outside** checks the case revision at claim, then again after observing the source but before starting the final transaction. It caught the change immediately after sampling the source. An update after that last revision check still slipped through.
- **Global SQL** and **per-case SQL** check at claim and in the transaction storing the outcome. The global check compares the sum of two monotone revisions with the opening sum. A change to either case forces a retry. The per-case check reads only the requested case. The controls use in-memory SQLite, one decision per database and the same Python clarification reader.
- **Tracked** runs the file-backed store with its actual issue, publication, claim and final commit operations. The per-case SQL control checks the same condition with a fixed opening revision. Matching results demonstrate the value of the transaction boundary. The experiment does not compare speed or crash recovery.

## Interpreting the boundaries

- In `before_claim` and `unavailable_before` the tracked worker skipped both reader callbacks. In `before_commit` and `unavailable_in_gap` it had already opened evidence. It withheld the result when the final write saw the new publication.
- In `out_of_order` the observer published revision 3 and then delivered revision 2 late. The older update was rejected. A repeat of revision 1 with the original fingerprint left the turn usable in `duplicate`. A new revision with that fingerprint and a change followed by a restoration both required fresh questions.
- In `missed_but_visible` the external reader caught a change with no publication. In `lagging_reader` only the publication revealed the change. In `both_missed` the reader lagged and no publication arrived. In `missed_in_gap` the unreported update came after sampling. Every method answered incorrectly in those last two cases.
- In `after_commit` every answer was current when committed and stale after publication. A historical success cannot establish current validity at delivery.

## Replay offline

Run from the checkout with Python 3.11 or later.

```sh
PYTHONPATH=src python3 -m experiments.tracked
PYTHONPATH=src python3 -m experiments.tracked --details > tracked.json
```

SHA-256 of the detailed report including the final LF is `1c3f4765b4cde23fca90ecd7374efc6bbcb4d025a8f1a18ed65fea9a6ff0388a`.

In the detailed file `b` is the opening fingerprint and `c` is the rerun. `source` and `published` describe the source and the authoritative publication at commit. A null publication fingerprint means unavailable. `after` is the source at the end of the script. Each method records its observation under `sampled`, with null for a skipped check. The script injects a change after sampling by saving the return value, applying the change and then returning that saved value. These are deterministic interleavings in one process. They measure behavior under selected schedules and cannot estimate operational error rates.
