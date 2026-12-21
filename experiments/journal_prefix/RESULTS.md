# Reusing a checked writer history in Python

Prefix used less first-delivery process CPU than list in **288 of 288 paired trials**. Both sent identical inventory, PWC1 frame and PWB1 supplier bytes. List runs the [earlier algorithm](../journal_partial/__init__.py) with the [current shared decoder](../../src/premisewire/binary.py). With a checked journal ready, list used 1.54–1.70 times the median first CPU of prefix at an empty opening and 14.99–21.76 times at 2,016 prior events.

Against inline PWJ1, prefix used less median first-delivery CPU in **4 of 48 cases**. All four had a checked journal ready, varied 512-byte evidence and gzip offered. Building that journal from supplied records erased the CPU advantage at every opening size.

## Where the bytes and time went

Each row covers 12 cases spanning 0, 124, 1,020 and 2,016 prior events and three evidence shapes. Two writers added 16 events each. The local journal contained the first writer's history through closing. Both partial methods paid for construction in the build cases. Inline needed no local journal.

| Local journal | Encoding | Smaller first exchange than inline | Lower median first CPU than inline | Positive first delay margin at 10 / 100 / 1,000 Mbit/s |
| --- | --- | ---: | ---: | ---: |
| Ready | Raw | 12 | 0 | 12 / 10 / 8 |
| Build | Raw | 12 | 0 | 6 / 4 / 0 |
| Ready | Gzip offered | 4 | 4 | 4 / 4 / 4 |
| Build | Gzip offered | 4 | 0 | 3 / 1 / 0 |

With gzip offered, inline used fewer bytes for tiny and repeated evidence at every opening. At 2,016 prior events plus 32 new ones, repeated evidence took 368 bytes inline and 500 with prefix. Varied evidence took 12,549 inline and 6,636 with prefix, including 83 for inventory, 62 for the frame and 6,491 for the supplier packet.

### 2,016 prior events, varied evidence, gzip offered

Median process CPU in milliseconds includes both endpoints. The first exchange includes construction where applicable. Each column has its own median.

| Method | Build | First | Retry alone | First plus retry |
| --- | ---: | ---: | ---: | ---: |
| Inline, ready case | — | 0.585 | 0.053 | 0.636 |
| List, ready | — | 7.512 | 0.057 | 7.569 |
| Prefix, ready | — | 0.501 | 0.0475 | 0.5495 |
| Inline, build case | — | 0.570 | 0.0525 | 0.6225 |
| List, build | 7.226 | 14.805 | 0.058 | 14.8635 |
| Prefix, build | 7.196 | 7.7095 | 0.0495 | 7.758 |

After one lost acknowledgment, resending and verifying the retained response brought totals to 25,098 bytes inline and 13,189 with either partial method. The receiver sent inventory once.

## Modeled delay

The margin adds median paired elapsed time saved to transfer time saved at a fixed symmetric rate, assuming sequential processing and transfer. Extra delay such as a separate inventory round trip consumes that margin. In the example above at 100 Mbit/s, the first margin was +0.553 ms ready and −6.661 ms with construction. A nonpositive margin leaves no allowance for extra delay. At 10, 100 and 1,000 Mbit/s respectively, margins were positive in 25, 19 and 12 first exchanges out of 48 and in 29, 21 and 12 cases with one retry.

These are synthetic local measurements on one Apple silicon Mac with Python 3.12.13 and zlib 1.2.12. Six balanced orders followed two warm-ups per case. Gzip level 6 ran separately on each message when offered, sending the smaller representation. The study excludes record acquisition, storage, network, transport overhead, acknowledgments, authentication and watch evaluation. The margins are projections only.

## Reproduce

Run the [measurement](timing.py) from the repository root. It verifies the [frozen plan](PLAN.md) before collecting samples.

```sh
PYTHONPATH=src python3 -m experiments.journal_prefix.timing > prefix-timing.json
shasum -a 256 prefix-timing.json
```

The original local JSON including its final newline had SHA-256 `fd42104d6873a4ccfefd41aefc17b897cb2ed7b3e2620c10d0e705872bf3a12f`. New timings change the digest.
