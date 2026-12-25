# What should a reviewer do after a suggestion is blocked?

A reviewer proposed keeping an earlier comparison. If a correction was
already reflected in the displayed menu, the host can explain why to use
its replacement. If the correction arrived while the menu was open, the
host withholds the comparison and asks for a fresh review. In both cases
the build itself can still pass.

**Fresh evidence made the difference.** A trusted script with live inputs
gave the same next steps as the checked explanation. The packet adds a
way for another reader to repeat that check before displaying guidance.
Use the simpler local path when the decision and display share one host.

## Comparison

The [60 synthetic reviews](cases.py) have different pairs of capture
histories from the [earlier menu study](../build_actions/RESULTS.md).
They span four to six required jobs and include 20 successes, 20 failures
and 20 timeouts. Each of five live actions occurs six times with the
original menu still current and six times after it became stale. Six
renewals change only the approval generation. The visible facts stay
identical.

We tried all six letters and one malformed suggestion per review,
cycling the menu rotation between reviews. Of 420 suggestions, 30 were
already supported and correctly produced no refusal. The table compares
[the same 390 blocked inputs](PLAN.md) against the same expected next
steps. Suggestions from one review are related.

| Method | Exact step / 390 | Asked for fresh review | Avoidable fresh reviews | Unsupported specific steps | Of which after withdrawal |
| --- | ---: | ---: | ---: | ---: | ---: |
| Generic refusal | 0 | 0 | 0 | 0 | 0 |
| Fixed template | 294 | 270 | 96 | 0 | 0 |
| Template using displayed menu | 240 | 24 | 0 | 150 | 30 |
| Direct script with live inputs | 390 | 174 | 0 | 0 | 0 |
| Independently checked explanation | 390 | 174 | 0 | 0 | 0 |

A generic refusal provides no step to score. The fixed template handles
letter errors and forbidden reads, then asks for a new review for all
other refusals. The cached template uses the same rules on the menu the
reviewer originally saw. The direct script rebuilds the menu from current
evidence before choosing guidance. The final method checks the evidence
at both issue and display. See the [baselines](policies.py).

The 174 fresh reviews consist of 150 suggestions on retired menus and
24 blocked choices on held reviews. The 96 specific responses divide
equally among keeping, replacing, using the first answer alone and
planning a new question. The remaining 120 cover 60 formatting errors
and 60 forbidden reads. These last two responses require no authority
or journal callback after the original menu is available.

## Disclosure and stale messages

Python and Node.js agreed on the exact bytes of all 390 packets and
messages. Every one of the 174 fresh-review responses used identical
packet bytes and display text, including 38 cases with an explicit
withdrawal. The response carries no job, verdict, record, proposal or
digest. Each detailed packet binds the displayed menu and the proposed
letter. Both readers rejected all 96 detailed packets in each of three
separate checks.

* The host renewed approval without changing the visible facts.
* A desk withdrew access.
* The host supplied another wrong letter for the same reason.

The 390 packets totaled 36,654 bytes, excluding transport and the
original menus. The displayed messages totaled 32,994 UTF-8 bytes.
The exact packet and message sequence has SHA-256
`a760b4292e79874c290209aa53353af07eb90ad20f956d527d63e05cc11e1fb8`.

This test examines the message content. It does not establish that
timings, logs or surrounding UI conceal the same information. A
recipient needs independent authorization and the original host inputs.
Treat guidance as read-only and check again before taking any action.
The study measures conformance to a specified policy. There were no
people, customer records or model calls in the experiment.

## Cost of a second check

Times are milliseconds on one Apple M5 with Python 3.12.13 and Node.js
26.5.0. Each column gives the median and the nearest-rank 95th percentile.

| Runtime | Response | Direct host | Issue, encode and verify |
| --- | --- | ---: | ---: |
| Python | Specific | 3.65 / 5.23 | 7.58 / 11.07 |
| Python | Fresh review | 3.45 / 5.09 | 7.09 / 10.57 |
| Python | Format or read | <0.01 / <0.01 | 0.030 / 0.039 |
| Node.js | Specific | 2.80 / 4.45 | 5.61 / 9.05 |
| Node.js | Fresh review | 2.62 / 4.17 | 5.21 / 8.38 |
| Node.js | Format or read | <0.01 / <0.01 | 0.016 / 0.019 |

The [timing run](timing.py) discards a complete warm-up, then measures
each of the 390 refusals twice, reversing which method runs first for each
input. It sums the issuing, encoding and verifying intervals per input.
Each runtime measures two readers locally using in-memory callbacks.
Setup, SQLite and transport are outside the timer. A preliminary run
overlapped other tests. The table uses a separate run after those tests.

## Reproduce

From an installed checkout with Python 3.11+ and Node.js 22+, run

```sh
python -m experiments.build_refusals
python -m experiments.build_refusals.timing
```

The first command checks the frozen fixtures and canonical output in
both runtimes. Timings will vary. The [SQLite guide](../../docs/build-refusals.md)
shows how to try a single correction, renewal or withdrawal.
