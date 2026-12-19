# How much work can one reviewer share?

With 32 questions under one policy, a Python queue took a median **0.786 ms**. Calling the previous full decision API 32 times took **34.865 ms**. A fixed application with trusted data and the business rules built in took **0.029 ms**. The queue helps when independent agents must verify a history and share rules. A service that already owns and trusts all the inputs has a much cheaper option.

## Can anything leak when an approval changes?

[Replay the reader](../../docs/policy-queue.md) on 72 authorized synthetic histories from the [interval study](../interval/RESULTS.md). Each one has four aligned workloads, with 1, 4, 16 and 32 questions across 1, 1, 4 and 8 files respectively. On six histories with a recovered failure we also simulate eight changes with 16 questions across four files.

Python sends to Node.js and Node.js sends to Python. Each receiver gets its own trusted inputs. The study demands identical original 32-byte stamps, ordered decisions, fired rules, read counts and outcomes in both directions. The independent application [reads the job rows](../policy_exchange/scenarios.py) and applies a [table of conditions](fixtures.py) shared with the fixture generator. This checks rule execution against the fixture, with no independent claim that its business rules are correct.

| Condition | Paired trials | What the receiver returned | Authority / history / policy reads |
| --- | ---: | --- | --- |
| Aligned | 288 | 3,816 answers | 4–11 / 1 / 1–8 |
| Revoked before starting | 6 | Denial | 1 / 0 / 0 |
| Revoked or policy pin replaced after reading one file | 12 | Denial | 3 / 1 / 1 |
| Revoked at final check | 6 | Denial | 7 / 1 / 4 |
| New order, later history or restored permission with a higher epoch | 18 | Mismatch | 7 / 1 / 4 |
| Edited stamp | 6 | Mismatch | 7 / 1 / 4 |

Count each direction once per row, so totals are **336 trials per direction**. No changed trial disclosed an answer. Tests also withdraw at every authority read, including after an incorrect stamp. These schedules exercise a cooperative host that reports current authority. A change after the last read remains possible. A host that reuses an epoch can hide a temporary change.

The [optional Open Policy Agent comparison](../../integrations/opa/README.md) runs real Rego over three verified facts per authorized history. PremiseWire, Rego and direct evaluation matched all 288 goal statuses on four questions per history. Those inputs cover eight distinct combinations of verified facts. That comparison tests the business rules. It does not compare the cost of verifying histories, permission enforcement or network delivery.

## Time and memory

These are medians per complete local decision. Time is in microseconds. Memory is median peak Python allocation in bytes measured with `tracemalloc` in a separate pass. It excludes the process baseline. The smaller workloads sometimes use more memory with a queue.

| Questions | Files | Direct µs | Separate µs | Queue µs | Direct bytes | Separate bytes | Queue bytes |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 6.9 | 574.9 | 482.7 | 2,105 | 19,863 | 21,025 |
| 4 | 1 | 10.2 | 2,664.8 | 526.2 | 2,545 | 26,392 | 21,015 |
| 4 | 4 | 10.0 | 2,356.9 | 590.1 | 2,545 | 25,066 | 20,935 |
| 16 | 1 | 22.2 | 15,766.8 | 679.5 | 5,456 | 52,584 | 24,714 |
| 16 | 4 | 23.4 | 10,898.3 | 819.8 | 4,208 | 34,669 | 21,090 |
| 16 | 8 | 22.9 | 10,089.5 | 924.5 | 4,320 | 34,139 | 21,018 |
| 32 | 1 | 29.4 | 34,865.3 | 786.4 | 8,348 | 79,921 | 26,826 |
| 32 | 4 | 25.3 | 22,356.9 | 916.1 | 5,788 | 43,967 | 22,332 |
| 32 | 8 | 27.1 | 20,342.7 | 1,060.5 | 5,628 | 40,667 | 21,188 |

* **Direct** scans trusted jobs once. It uses local rules and trusted policy identifiers. It does no policy or history verification.
* **Separate** runs the [single decision](../../src/premisewire/interval_policy.py) for each goal and combines its results. Each call verifies the entire interval, parses its file, constructs observations and uses the full goal evaluator.
* **Queue** verifies the interval once, parses each file once and evaluates all its goals in one pass. It also checks authority repeatedly. It skips constructing observation logs and computing repair plans. The timing difference combines these effects.

We used Python 3.12.13 on an Apple M5. The [benchmark](cost.py) takes four histories from held-out block 1, covering steady success, recovery, unresolved checks and failure. It warms each method once per workload, repeats each history three times in rotating method order and checks every result against direct evaluation. The 12 samples per cell are repeated local observations. They do not estimate production throughput.

All three methods start with in-memory history, approvals and policy bytes. Timings include reader setup and output construction. They exclude fixture generation, disk, network, remote authorization, stamping and stamp comparison. Each question has two rules through 16 questions. At 32 there is only one rule per question to fit a single file. Compare file counts **within** a workload. Splitting the rules also reduces how many fired IDs each answer contains.

## Reproduce

Run in the project root with Python 3.11+ and Node.js 22+. The first line prints the full deterministic replay. The other lines use a temporary directory for your own timing file and offline page.

```sh
export PYTHONPATH=src
python3 -m experiments.policy_queue --details
bench="$(mktemp -d)"
python3 -m experiments.policy_queue.cost > "$bench/timings.json"
python3 -m examples.policy_queue_demo "$bench/timings.json" > "$bench/queue.html"
printf '%s\n' "$bench/queue.html"
```

The SHA-256 of the detailed replay including its final LF is `6ab0d2bb4b90ce763ea18073807d54c29ebd33c7d074604b04c60af4efba0852`. Timing results vary by machine and load.
