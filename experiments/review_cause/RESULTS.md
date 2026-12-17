# Which observation first changed the review?

Take a run that failed, passed, failed and failed again. A reviewer last saw the first failure. The last two verdicts agree. The event that needs explaining is the earlier pass at revision 2. A reviewer who saw that pass instead needs the failure at revision 3. Both readers use the same final evidence.

## Reproduce the comparison

Run from the checkout with Python 3.11 or later. The experiment uses synthetic data and needs no network or model.

```sh
PYTHONPATH=src python3 -m experiments.review_cause --details > review-cause.json
PYTHONPATH=src python3 -m experiments.review_cause --measure > review-cost.json
```

The detailed comparison has SHA-256 `f3b01f7c7283d0fbe3035be71c9e9c8d4403527f1a1809298f97786836bcee53` including the final line feed. Omit `--details` for a summary. Timing results vary. Use `--measure --smoke --trials 1` for one short timing check.

## Results

| Message sent | Exact cause or correctly absent | Missed | Wrong cause | Total bytes |
| --- | ---: | ---: | ---: | ---: |
| Last two selected observations | 186 | 70 | 140 | 69,180 |
| Selected observations from last display through current | 396 | 0 | 0 | 79,604 |
| Required job records from all four observations | 396 | 0 | 0 | 251,424 |
| Checked first cause | 396 | 0 | 0 | 73,284 |

The reference found 144 first field changes, 118 interruptions and 60 restorations. Of the 74 reviews without fresh activity, 68 were still open and six were clear. A miss means the method reported no event. Each wrong cause identified a later event. No method reported an event where none was due.

The last pair sufficed for all 132 reviews last displayed at revision 3. With a previous display at revision 2 it missed 24 events and selected the wrong one 60 times. At revision 1 those counts rose to 46 and 80. The result depends strongly on how long reviewers are away.

The checked messages used 7.9% fewer bytes overall than the selected interval, and 5.9% more than the last pair. The selected interval was smaller than the checked message on 138 individual reviews. All counts use uncompressed canonical UTF-8 JSON without a trailing newline. Each control carries a format, a context digest of the same width and its rows. The checked message carries its own format, context, attention and cause. **Every reader is assumed to already have the trusted host inputs.** The table excludes distributing histories, permissions and display checkpoints. When an application already has everything needed to recompute the event, local calculation alone requires zero message bytes.

## What else does each message reveal?

- The job replay contains 2,592 required job records. From attempt numbers, job IDs, phases and conclusions a reader can derive 864 values of the field outside the requested selection. We count one value per available revision for each single-field review. This is a hypothetical comparison on synthetic data. Sending those records to an agent with a narrower grant would exceed the requested scope.
- The selected interval includes 928 field values outside the first event. The last pair includes 718. These values are in scope but unnecessary to state the first event. A value counts as part of the event only for a field that changed and only at the two revisions on that boundary. A gap or absent cause needs no field values.
- The checked message contains no extra field values and no raw job records. It still reveals the attention state and, for new activity, the cause and any reported revision. Its host needs local access to the evidence for verification. These counts describe message contents only.

## Method and limits

The grid covers all 44 four-position sequences of passing attempts, failing attempts and unavailable observations with an available start and no consecutive gaps. Each available observation is a new attempt with new job IDs. Each sequence has three field selections and three possible previous displays. The opening and original baseline are always revision 1. This gives 396 overlapping reviews. The construction makes the first receipt obsolete as soon as a later attempt appears. It overrepresents changes and outages by design.

The [job calculation](../recheck/__init__.py) derives verdicts and receipt currency from the scheduled jobs. For each selected field the study finds its first departure from the displayed value before the next gap, then takes the earliest position across fields. A tied change includes both. A gap interrupts the comparison. A display during an outage is followed by restoration when evidence returns. The [reader](../../src/premisewire/review_cause.py) separately walks adjacent observations on the checked feed. The test requires exact canonical agreement with the expected packet and verifies that a receiving call reproduces it.

The three controls use the same job calculation and first-event rule as the reference on their respective transmitted rows. They test how much information those rows retain. They have no independent verifier. Only the first cause is scored across methods. Distinguishing open from clear is checked separately on the actual packet.

Nineteen additional examples cover an already obsolete receipt, changes at different times, missing evidence, repeated displays and access changes. Withheld cases receive unreadable feed bytes. Three substitutions change the previous display, reviewer or note version while keeping the same visible cause. The receiver rejected all three original packets under the substituted contexts. These cases are outside the grid totals.

## Verification cost

| Observations | Local feed bytes | Packet bytes | Median verification ms |
| ---: | ---: | ---: | ---: |
| 4 | 3,745 | 217 | 0.57 |
| 64 | 57,800 | 218 | 8.53 |
| 256 | 230,949 | 219 | 34.20 |

One local Python 3.12.13 run used five timed verifications per size after one warm-up. The reviewer selected verdict only. Every attempt failed until the final pass, requiring a check through the last revision. Each call reads the packet and verifies the pinned feed from memory. The timer excludes file I/O, sender work, fixture construction and checking the returned result against the reference. A short message still requires the receiver to verify the history. The results measure neither human time saved nor production accuracy.
