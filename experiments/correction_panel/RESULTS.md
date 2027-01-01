# What stays visible when one permission changes?

A [panel](../../docs/correction-panel.md) allowed the host to show
**320 of 320 permitted answers** across 24 scripted cases when each
export could stand alone. Requiring complete sections of four left
208 visible. Requiring the whole dashboard left 80. The policy choice
matters more here than the speed of the reader. Only the host can decide
which claims have meaning on their own.

## Availability and cost

The [plan](PLAN.md) covered 8 or 32 approvals, 128 or 2,048 journal events
and six permission patterns. Each policy saw the same 480 positions,
including 160 denied by the host. This table counts each distinct case
once. It excludes the additional runs used to measure latency.

| Policy | Answers shown | Permitted answers hidden | Empty panels | Packets | Total bytes | Grant queries | Journal reads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Whole | 80 | 240 | 20 | 4 | 32,464 | 36 | 4 |
| Four | 208 | 112 | 12 | 12 | 84,656 | 60 | 12 |
| Independent | 320 | 0 | 4 | 20 | 130,448 | 84 | 20 |
| Individual | 320 | 0 | 4 | 20 | 130,448 | 44 | 20 |

**Whole**, **Four** and **Independent** used the same API with different
layouts. Every successful request produced one ordinary group. Even
when several sections survived, the message contained no section
boundaries. **Individual** used a prepared reader for each independent
answer. It shared one journal read and a serialized host decision across
the display. Both independent methods produced identical canonical bytes.

The host issued one SQLite permission query per decision. A successful
panel used four decisions, before lookup, after lookup, before returning
the group and after encoding at the display boundary. Individual used
one initial query and a final check. Both methods rely on a single
synchronous host. A denial of every complete section cost one query,
zero approval lookups and zero journal reads.

## Timing the current dashboard

The three passes timed **2,304 attempts** in 576 matched sets. Each cell
below gives **median / maximum milliseconds** across 24 attempts. Read
across a row with no denials to compare the same output. When the first
approval was denied, Four returned three fewer answers than Independent.
Whole withheld the result. Timing includes the final host check and
canonical encoding. All readers were warm.

| Events | Approvals | Denied | Individual ms | Independent ms | Four ms | Whole ms |
| ---: | ---: | --- | ---: | ---: | ---: | ---: |
| 128 | 8 | None | 1.201 / 4.930 | 1.244 / 2.097 | 1.279 / 2.074 | 1.176 / 2.326 |
| 128 | 8 | First | 1.090 / 2.085 | 1.192 / 2.161 | 1.182 / 1.742 | Withheld |
| 128 | 32 | None | 2.128 / 9.477 | 2.276 / 4.188 | 2.325 / 12.158 | 2.063 / 5.119 |
| 128 | 32 | First | 2.046 / 3.797 | 2.048 / 3.603 | 2.142 / 3.352 | Withheld |
| 2,048 | 8 | None | 14.712 / 32.206 | 14.497 / 21.351 | 13.819 / 31.592 | 14.001 / 32.611 |
| 2,048 | 8 | First | 14.709 / 31.944 | 13.861 / 31.876 | 14.166 / 35.331 | Withheld |
| 2,048 | 32 | None | 18.951 / 23.382 | 14.699 / 24.984 | 14.639 / 27.198 | 15.287 / 19.974 |
| 2,048 | 32 | First | 18.747 / 31.231 | 15.419 / 22.825 | 15.100 / 23.837 | Withheld |

Independent was faster than Individual in 189 of 240 nonempty pairs at
2,048 events and 95 of 240 at 128 events. At 32 approvals and 2,048 events,
the median time to display the 31 remaining answers was 15.419 ms versus
18.747 ms. With 8 approvals at 128 events it took 1.192 ms versus 1.090 ms.
The extra selection checks can cost more than the work saved on a short
history.

Empty decisions are summarized separately across all workloads. They
deliver no answers.

| Policy | Empty attempts | Median / maximum ms |
| --- | ---: | ---: |
| Whole | 480 | 0.025 / 3.200 |
| Four | 288 | 0.028 / 0.721 |
| Independent | 96 | 0.032 / 0.162 |
| Individual | 96 | 0.014 / 0.061 |

Each pass used a fresh Linux ARM64 container with Python 3.12.15, one
CPU, 64 MiB, no swap and no network on a shared Mac. Peak process RSS
was 41,196 KiB including the fixture and scoring. There were no recorded
out-of-memory kills. These tests do not measure inference, cold startup,
remote grant calls, concurrent database writers or a physical low-end PC.

## What the checks establish

Every output matched fresh verification of precisely the selected rows.
The [Node.js replay](peer.mjs) rebuilt the host's selection from the
layout and scripted permission pattern independently of the incoming
bytes. It verified 608 answers in 36 panels, observed 36 empty decisions
and rejected 108 changed packets or decisions. This peer had separate
permission to inspect the synthetic history.

Across four histories, each of nine staged interruptions prevented
display. At lookup and at the final library check, the reader withheld
the result. After encoding, the host detected the change and discarded
the packet. The host must own that last decision. There is no automatic
retry with a smaller set.

The checks covered known withheld identifiers, positions and counts in
the test packets. A recipient can still see the number of answers sent.
These fixtures had distinct claim names. They cannot establish privacy
against inference from shared claims, packet sizes or timing.

## Reproduce

Run the deterministic check from the checkout with Python 3.11+ and
Node.js 22+.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_panel
```

The study fingerprint is
`3fb0496e477aab3a88dc9a3e13e9b5e071dc8cabc86e9154a8f3a00f0c6bf871`.
Each pass crosses both source journal modes and all four orders in
the [schedule](study.py). For timing, use a fresh one-CPU Linux process
per pass. This example assumes CPU 0 is available.

```sh
export PYTHONPATH=src
for pass in 0 1 2
do
    taskset -c 0 python3 -B -W error -m experiments.correction_panel --measure "$pass"
done
```
