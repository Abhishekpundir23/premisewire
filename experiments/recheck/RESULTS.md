# When does a release note need another question?

In `run-02-23`, the required jobs pass twice. A reviewer who recorded only the verdict can keep the note. A reviewer who recorded that the original receipt was current needs a follow-up. The passing rerun produced new evidence.

In `run-08-13`, the required jobs pass, fail and pass again. Comparing the first and last verdicts misses the intervening failure. Our review rule requires continuity across every observation since the note was written.

The [checked review](../../src/premisewire/recheck.py) agreed with an independent calculation from the job records on all **108 synthetic reviews**. It preserved 23 of 81 ordinary notes and recommended 58 follow-ups. No method issued a fresh answer.

## Ordinary updates

Each of nine linked [pilot histories](../../src/premisewire/pilot_demo.py) has three observations. We test 1→2, 2→3 and 1→3 separately for status, receipt and both. Each review makes **one decision at the end**. A method that asks whenever a revision advances recommends one follow-up even if two updates arrived together. Of the 54 single-update reviews, 22 notes remained eligible. Just one of the 27 longer reviews did.

| Method | Ask | Eligible notes withheld | Retain | Unsafe retentions | Stale fields | Extra fields |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ask on every revision | 81 | 23 | 0 | 0 | 0 | 0 |
| Reuse requested fields if both endpoints pass | 69 | 18 | 12 | 7 | 6 | 0 |
| Reuse the full card if both endpoints pass | 69 | 18 | 12 | 7 | 9 | 8 |
| Compare requested fields only at the endpoints | 56 | 0 | 25 | 2 | 0 | 0 |
| Recompute from jobs over the whole interval | 58 | 0 | 23 | 0 | 0 | 0 |
| Checked review | 58 | 0 | 23 | 0 | 0 | 0 |

- A note is **eligible** if the host allows this comparison, the original selection is independently confirmed and all requested values stayed observable and unchanged. The job calculation sets this reference. Every eligible note withheld here corresponds to one avoidable question.
- An **unsafe retention** keeps an ineligible note. A **stale field** is an opening claim that is false at the target. Both endpoint errors involved restored verdicts, one passing and one unknown. Neither verdict was stale at the target.
- The full-card control models a host copying both cached fields into the review whenever both verdicts pass. An **extra field** falls outside the original selection. Of its nine stale fields, six were requested and three were extra. These are simulated exposures within a host that could compare both fields. The experiment sends nothing to a recipient.

## Availability and permission controls

| Checked review | Reviews | Grant covers selection | Retain | Ask | Wait | Deny |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary | 81 | 81 | 23 | 58 | 0 | 0 |
| Availability | 12 | 12 | 3 | 6 | 3 | 0 |
| Permissions | 15 | 8 | 1 | 7 | 0 | 7 |

An unavailable target calls for waiting. Restoring the same capture or observing a rerun after a gap requires a follow-up for all three selections. A gap before the opening has no effect. The endpoint comparison incorrectly retained four notes across gaps.

Each method requires a fresh comparison grant covering the selection. We narrowed the grant to status or receipt and separately revoked it. Seven attempts failed this check. Three missing and three conflicting confirmations required clarification. Of the two matching single-field grants, the verdict stayed the same and the original receipt ceased to be current. A passing-verdict shortcut requires access to status, and the full card requires both fields. Each asks instead when that additional access is missing.

## What the replay verifies

The [replay](./__init__.py) starts with 108 confirmed opening answers from the real [tracked store](../../docs/tracked.md), one consumed turn per review. It checks each projection before publishing the later history. Even the missing-confirmation scenarios start with a valid answer and lose the independent record later. The simulated collector supplies the approved feed digest and the host saves the opening observer head. Each comparison requires its own grant. Of 108 attempts, 101 had a covering grant. A `retain` decision concerns the existing note only. Delivering a new answer requires separate authorization, confirmation and a fresh turn.

The reference uses only required job names, IDs, phases, conclusions and attempt numbers within each fixed run. A completed failure or timeout refutes the verdict. Success on every required job supports it. All other combinations are unknown. The receipt remains current when the attempt and the decisive job records match observation 1, even when the note opened later. The [tests](../../tests/test_recheck_study.py) also compare these independently derived values with the capture fields.

The windows overlap and the controls reuse run 02. Counts describe this scripted workload. Changes absent from the collector remain invisible. The study measures neither live error rates nor reviewer time.

## Replay offline

Run from the checkout with Python 3.11 or later.

```sh
PYTHONPATH=src python3 -m experiments.recheck
PYTHONPATH=src python3 -m experiments.recheck --details > recheck.json
```

The detailed JSON includes synthetic observations for scoring, the opening and target positions, the comparison grant and confirmation, and each method's decision. SHA-256 including the final LF is `2a8948292f17170ca7172133ccf252b83f2d1e435debffca4195029dcb6a8e0f`.
