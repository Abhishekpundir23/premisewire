# Repeated displays after an approved correction

**Use a [prepared reader](../../docs/prepared-correction.md) when the
same question stays open.** For a late correction at 2,048 events,
median warm display fell from 29.984 ms to 0.162 ms. Opening the reader
cost 30.318 ms. Preparing for a single display can cost more than fresh
verification.

## Did it meet the plan?

Yes. The [plan](PLAN.md) required the same answers and refusals, a
prepared late display below twice the early cost, and at least ten of
twelve late trials at 2,048 events covering setup by the third display.

- The two paths matched on the canonical answers and displayed text
  in 96 pairs. Both recovered one 68-byte update per trial and reached
  two reports for the export and one against. Both withheld results for
  a delayed host announcement and revoked access. Renewing access at
  the same pin invalidated the earlier receipt. Each reader sampled
  its live grant 23 times, excluding separate diagnostics.
- On the [32 earlier sequences](../correction_answers/RESULTS.md) the
  prepared reader matched fresh verification on 256 displays and 64
  refusals. The [Node.js peer](../correction_answers/peer.mjs) checked
  all 320 results, including outcomes after reopening.
- Prepared display cost 0.162 ms for a late correction and 0.161 ms for
  an early one at 2,048 events. Eleven late pairs at this size needed two
  warm displays to cover setup. One needed just one. Across all sizes,
  80 pairs needed two displays and 16 needed one.

## Timing

Each row summarizes **12 matched pairs**. An early correction preceded
the unrelated reports. A late one followed them. Times are medians in
milliseconds. Display uses the median of five warm renders per trial.
The setup column applies only to preparation. Recovery excludes setup.
Reopening includes it. The final column counts pairs that covered setup
by the third warm display, using the [paired saving](study.py) and
giving no credit for faster recovery.

| Events | Edit | Setup | Display fresh | Display prepared | Recovery fresh | Recovery prepared | Reopen fresh | Reopen prepared | Covered by 3 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | Early | 0.149 | 0.184 | 0.044 | 1.421 | 1.308 | 0.680 | 0.667 | 12 |
| 8 | Late | 0.198 | 0.230 | 0.041 | 1.443 | 1.217 | 0.731 | 0.712 | 12 |
| 128 | Early | 0.155 | 0.193 | 0.051 | 4.206 | 4.131 | 2.846 | 2.853 | 12 |
| 128 | Late | 1.964 | 1.992 | 0.051 | 6.022 | 4.067 | 4.603 | 4.647 | 12 |
| 512 | Early | 0.158 | 0.223 | 0.073 | 13.205 | 13.105 | 9.614 | 9.643 | 12 |
| 512 | Late | 7.744 | 7.644 | 0.073 | 20.703 | 13.065 | 17.059 | 17.024 | 12 |
| 2048 | Early | 0.174 | 0.301 | 0.161 | 49.305 | 49.512 | 36.983 | 36.862 | 12 |
| 2048 | Late | 30.318 | 29.984 | 0.162 | 79.952 | 48.338 | 66.178 | 66.300 | 12 |

For late corrections at 2,048 events, adding setup to each trial's
typical warm display gave a median of **30.482 ms** against **29.984 ms**
fresh. This is an estimate for a single request using warm display costs.
The measured reopen results tell a similar story. Across all 96 pairs,
preparation was faster in 46 reopens, 77 recoveries and 96 warm displays.
An early correction at 2,048 events saw almost no recovery benefit.
Reading and applying the journal update still costs time.

## What the reader checks

The [replay](replay.py) also timed three operations separately after
the comparison. They are historical verification, two live host grant
lookups including the observer and counting the current reports. Each
diagnostic column gives the median in milliseconds. These are separate
calls with different overheads. Their times need not sum to display time.
The last two columns give the maximum individual render across 60
samples per method in each row.

| Events | Edit | Verify history | Two grant lookups | Count reports | Slowest fresh | Slowest prepared |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 8 | Early | 0.130 | 0.042 | 0.002 | 0.289 | 0.090 |
| 8 | Late | 0.177 | 0.040 | 0.002 | 0.349 | 0.087 |
| 128 | Early | 0.138 | 0.043 | 0.009 | 0.332 | 0.130 |
| 128 | Late | 1.905 | 0.046 | 0.009 | 2.839 | 0.096 |
| 512 | Early | 0.143 | 0.044 | 0.034 | 0.360 | 0.143 |
| 512 | Late | 7.500 | 0.049 | 0.034 | 11.669 | 0.138 |
| 2048 | Early | 0.158 | 0.045 | 0.138 | 0.588 | 0.313 |
| 2048 | Late | 29.670 | 0.053 | 0.135 | 45.813 | 0.300 |

At 2,048 events the cost of checking the history varied sharply with
the position of the edit. Preparing removes that repeated work. The
reader still counts reports on every request, so display cost grows
with the current journal.

## Memory and limits

In 12 separate heap trials, 16 active contexts allocated 7,104 additional
traced bytes in total each time, or 444 bytes per reader on average.
After closing and dropping them, 32 traced bytes remained above the
starting measurement. This covers Python allocations with shared
original inputs. It excludes the host, source journal, receiving stores
and any inputs the host retains. The largest peak process RSS across
the three timing passes was 39,720 KiB for both methods and the publisher
together. There is no per-method RSS estimate.

The six measurement runs used Python 3.12.15 on one Linux ARM64 virtual
CPU in containers on a shared Mac. Each had a 64 MiB memory limit,
no swap and no network. Synthetic reports and local SQLite cannot
establish performance for a deployed service, a language model or a
physical entry-level PC. No latency deadline follows from these samples.

## Reproduce

Run the deterministic check with Python and Node.js 22 or later from
the checkout. This includes both SQLite modes, both edit positions and
both method orders for the short case, then all 320 peer checks.

```sh
export PYTHONPATH=src
python3 -m experiments.prepared_correction
```

The study fingerprint is
`10c2fda4f296254d943df3ba33feefd7b75f56268b5dee20ec784096c259a484`.
To time the comparison, run each pass in a fresh Linux process under
the limits above. This example assumes CPU 0 is available. The timing
and memory commands print measurements without evidence or replies.

```sh
export PYTHONPATH=src
for pass in 0 1 2
do
    taskset -c 0 python3 -B -W error -m experiments.prepared_correction --measure latency --repeat "$pass"
    taskset -c 0 python3 -B -W error -m experiments.prepared_correction --measure memory --repeat "$pass"
done
```
