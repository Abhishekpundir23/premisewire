# Checking the live source without rebuilding it on every read

**Keep the Python [observer](../../docs/replica-observer.md) optional.**
At 2,048 events it reduced median warm display time by 81% and median
recovery time by 50% against repeated full reads. It beat full reads in
all 12 matched trials at this size for each operation. A separate host
announcement was competitive in steady state and cheaper on restart,
but it served yesterday's answer when publication got ahead of the host.

## What the reader saw

All [180 synthetic trials](PLAN.md) reached the same outcomes. An
additional pass changed the count without changing the verdict. The
next report introduced a conflict. Readers checked 70 and 68 byte
updates respectively against the publisher's exact suffixes. Each
trial made 25 calls to check the display grant across the workflow,
including receipt verification, revocation, renewal and reopening.
Each fresh review has its own identity. We checked receipts within each
trial and compared outcomes across trials.

In a separate eight-event probe we held back the host announcement
of a failure. Full and observer both withheld the earlier answer.
Announcement alone still displayed **supported**. The grant database
can be sufficient if it is itself the publication authority. A delayed
copy of the source pin cannot offer that guarantee.

## Where time went

Each cell for elapsed time gives **median / maximum milliseconds** over
12 samples per row. The last column gives median logical KiB read in the
same operation order. A displayed 0.0 can include a small read. At
2,048 events warm display read 618,744 bytes for full, 64 for observer
and 32 for announcement. The [Linux counters](https://man7.org/linux/man-pages/man5/proc_pid_io.5.html)
include reads served by caches. Physical I/O may differ.

| Events | Method | Display ms | Recovery ms | Reopen ms | Read KiB, display / recovery / reopen |
| ---: | --- | ---: | ---: | ---: | ---: |
| 8 | full | 0.72 / 0.79 | 2.23 / 4.45 | 0.92 / 1.08 | 44.2 / 112.7 / 64.5 |
| 8 | observer | 0.25 / 0.40 | 1.38 / 35.14 | 0.74 / 0.87 | 0.1 / 44.3 / 52.5 |
| 8 | announcement | 0.22 / 0.42 | 1.53 / 3.19 | 0.44 / 0.64 | 0.0 / 46.4 / 20.2 |
| 128 | full | 4.72 / 5.56 | 11.20 / 17.45 | 6.18 / 15.84 | 76.2 / 176.7 / 96.5 |
| 128 | observer | 1.11 / 2.29 | 5.90 / 7.44 | 4.60 / 5.39 | 0.1 / 60.3 / 68.5 |
| 128 | announcement | 1.08 / 3.86 | 5.61 / 9.97 | 1.96 / 5.46 | 0.0 / 62.4 / 20.2 |
| 512 | full | 19.08 / 24.80 | 40.38 / 43.89 | 22.20 / 29.97 | 180.2 / 416.7 / 216.5 |
| 512 | observer | 3.94 / 9.44 | 20.23 / 25.73 | 15.94 / 23.06 | 0.1 / 144.3 / 136.5 |
| 512 | announcement | 4.00 / 14.70 | 20.87 / 28.41 | 7.83 / 15.31 | 0.0 / 146.4 / 36.2 |
| 1024 | full | 41.01 / 60.90 | 81.47 / 110.10 | 41.58 / 71.15 | 316.2 / 712.7 / 366.5 |
| 1024 | observer | 7.66 / 17.26 | 34.39 / 59.79 | 28.84 / 41.09 | 0.1 / 236.3 / 218.5 |
| 1024 | announcement | 7.82 / 31.34 | 37.52 / 52.69 | 20.46 / 43.37 | 0.0 / 238.4 / 50.2 |
| 2048 | full | 80.19 / 104.67 | 167.87 / 198.32 | 91.70 / 135.67 | 604.2 / 1336.7 / 678.5 |
| 2048 | observer | 15.39 / 35.63 | 83.33 / 118.43 | 58.96 / 79.29 | 0.1 / 428.3 / 386.5 |
| 2048 | announcement | 15.64 / 46.49 | 82.40 / 124.68 | 28.03 / 60.13 | 0.0 / 430.4 / 74.2 |

Across all 60 matched trials the observer was faster than full for
60 displays, 58 recoveries and 59 reopens. Even the eight-event observer
had a 35.14 ms recovery. These samples do not establish a latency bound.
Maximum process RSS over three passes was 38,240 KiB for full, 38,692 KiB
for observer and 38,208 KiB for announcement. This includes the synthetic
publisher and reader in one process. The difference of 452 KiB between
the observer and full peaks is not an estimate of memory per reader.

### How old is the correction?

The pooled median falls between two very different workloads. At 2,048
events, the unrelated history arrived either after the edit (early
correction) or before it (late correction). These are medians in
milliseconds over six trials per row.

| Method | Correction | Display | Recovery | Reopen |
| --- | --- | ---: | ---: | ---: |
| full | early | 58.22 | 141.06 | 67.95 |
| full | late | 89.52 | 177.13 | 99.18 |
| observer | early | 0.37 | 52.13 | 43.24 |
| observer | late | 32.72 | 93.77 | 71.69 |
| announcement | early | 0.38 | 56.03 | 12.50 |
| announcement | late | 34.49 | 91.46 | 45.61 |

The observer avoids reconstructing an unchanged source. The reader
still verifies the historical correction and counts current reports.
A late edit has much larger before and after histories to check. The
split suggests measuring that verification separately before optimizing
the source further.

## Reproduce the comparison

Run from the checkout to check all three methods with both journal
modes and both correction positions, then run the lag probe.

```sh
export PYTHONPATH=src
python3 -m experiments.replica_observer
```

The input and implementation fingerprint is
`304652bb00e03360414bba0d2e9787ef092b666beb6e6589124fd1bfa9d30928`.
For timing, run each method and pass in a fresh Linux process with
one available CPU. Here is one example on a host with CPU 0 available.

```sh
export PYTHONPATH=src
taskset -c 0 python3 -B -W error -m experiments.replica_observer --measure observer --repeat 0
```

The run used Python 3.12.15 in nine Linux ARM64 containers on a shared
Mac. Each container had CPU 0, 64 MiB of memory, no swap and no network.
Pass 0 used full, observer, announcement. Each subsequent pass moved
the first method to the end. The [schedule](study.py) shuffles the same
20 conditions per pass. See the [plan](PLAN.md) for counter overhead
and the decision criteria.

- **Display** renders from a retained receiving journal with two live
  grant checks.
- **Recovery** returns the structured answer after the second missed
  report. It includes the first source check after publication, one
  68-byte update, the reader's SQLite work and three grant checks.
- **Reopen** reads the saved journal and renders again. For the observer
  this includes acquiring the opening pin and checking the source from
  scratch. The process and grant connection remain warm.

The [replay](replay.py) excludes preparation, publication and separate
receipt checks from the timers. The study measures a local SQLite
workflow with scripted evidence. It gives no model accuracy, remote
service latency or physical low-end PC performance estimate.

## Replaying after the reader update

For the measured source use the [original checkout](https://github.com/Abhishekpundir23/premisewire/tree/242a20475da7ac3f1e5d8f1a09ca7719b0a1c43f/experiments/replica_observer).
Version 0.87.0 shares live checks with the prepared reader. This changed
the implementation fingerprint to
`a92bce7118fc8d4f905cb5f9ee658e654676fb373e3e184b7613940b6776e84e`.
The deterministic replay matched every other field of the earlier result.
The timings above remain those of the original run.
