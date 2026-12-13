# When a recipient should wait

**A desk can have enough evidence for its own answer and still be behind.** In 21 scripted schedules, a local check alone accepted three superseded decisions, two during outages and two on divergent histories. Requiring an independently supplied minimum for writers that could affect the decision prevented all seven errors. A purpose-built SQLite application made the same decisions with smaller messages and less work. The open question is how much custom code a shared policy can replace across workflows.

## Reproduce the comparison

```sh
PYTHONPATH=src python3 -m experiments.checkpoint --details > checkpoint-study.json
PYTHONPATH=src python3 -m experiments.checkpoint --timing
PYTHONPATH=src python3 -m examples.checkpoint_demo > checkpoint.html
```

The [experiment](../experiments/checkpoint.py) creates fresh local databases. The [tests](../tests/test_checkpoint_study.py) independently label eligibility using writer events, availability and common prefixes. The [offline replay](checkpoint.md) illustrates the failure modes on a separate release network. Neither exercise contacts a model, a customer or an external service.

## A current read during delivery

A build and a signature support shipping. The build writer can also publish notes. A second writer on that same node can publish only memos. Documentation has its own writer and no connection to shipping. The desk has a valid review and a notice in flight. Each attempt supplies the desk's current publication and an independent authority observation. The two histories can be ahead, behind, crossed or divergent. In this panel the authority does not change between the read and the attempted write.

A decision is eligible if active supporting observations from the review remain current across the relevant histories, required sources are available and those histories have no known fork. Renewing a pass with different evidence invalidates the citation. A memo alone does not. Eligibility uses the full test schedule, including information a reader may have to wait for. Eleven cases were eligible immediately, three of those with the desk ahead. Fourteen were eligible at least once.

| Method | Writes | Stale | Unavailable | Forked | Unnecessary holds on first try / retry | Eligible cases missed | Resumed cases / total steps to resume |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Local only | 20 | 3 | 2 | 2 | 0 / 0 | 1 | 2 / 3 |
| Exact snapshot | 11 | 0 | 0 | 0 | 10 / 2 | 3 | 10 / 13 |
| Network prefixes | 13 | 0 | 0 | 0 | 7 / 1 | 1 | 9 / 11 |
| Dependency prefixes | 14 | 0 | 0 | 0 | 3 / 1 | 0 | 6 / 8 |
| Input writer prefixes | 14 | 0 | 0 | 0 | 2 / 1 | 0 | 5 / 7 |
| Fixed application | 14 | 0 | 0 | 0 | 2 / 1 | 0 | 5 / 7 |

Each run stops at its first write. A SQLite trigger counts the actual PremiseWire completions. The control writes directly to an effects table. The three error columns are disjoint. Two stale writes lost positive support. The third retained the verdict with different evidence. The local check committed during an authority outage in a case that later recovered, consuming its one opportunity. Holds count individual attempts. Misses count cases with no valid write by the end of the script. Steps count subsequent scheduled publications before a successful retry, excluding missed work.

The exact snapshot missed two desks already ahead and one unrelated fork. The network check also waited on the unrelated fork. Selecting dependencies avoided all three misses. Selecting writers additionally let the memo-only writer advance freely. Both remaining first holds were notes from a writer also permitted to change a build result. The prefix cannot reveal what an unseen event said.

## Cost of waiting

| Method | Checkpoint bytes per try | Tries | Total bytes | Median resume time in ms |
| --- | ---: | ---: | ---: | ---: |
| Local only | 0 | 24 | 0 | 0.82 |
| Exact snapshot | 148 | 39 | 5,772 | 1.02 |
| Network | 449–515 | 37 | 16,772 | 1.06 |
| Dependencies | 365–431 | 34 | 12,563 | 1.03 |
| Inputs | 348–355 | 33 | 11,505 | 1.03 |
| Fixed application | 172–173 | 33 | 5,706 | 0.46 |

Counts cover canonical checkpoint bytes per attempt without the optional newline. They exclude the 255-byte PremiseWire notice, replies, acknowledgements, transfer of missing history, framing, transport and storage. The control assumes a fixed route and hard-codes two relevant writers, their active IDs and the required availability check. It hashes the full writer prefix and consumes a prebuilt view. It does less validation and has no portable policy or notice verifier. The byte comparison isolates the additional authority response.

Timings are one local Python 3.12 run, nine repetitions per method, after a recipient outage. Resume includes publishing the restored view, issuing a fresh answer and retrying through the database commit. It excludes initial setup, network latency, time offline and the effect audit. These small samples do not estimate production latency. Rerun with `--timing` to measure your machine.

## Two different ordering failures

**A newer answer arrives first.** The desk learns of a failure or authority outage. After reopening, it receives a delayed earlier answer still consistent with its own history. Finally it catches up or the outage clears. Repeat for four scopes, keeping the same three attempts per trial.

| Policy | Initial holds | Writes on older retry | On recovery | Authority bytes over 24 attempts |
| --- | ---: | ---: | --- | ---: |
| Check each answer alone | 8 | 8, including 4 stale and 4 unavailable | 8 historical duplicates | 7,881 |
| Remember highest epoch | 8 | 0 | 4 stale reviews and 4 valid writes | 8,121 |

The single-digit epoch cost ten bytes per attempt. A higher number is trusted only because the authority controls it. The [ordered guard](checkpoint.md#ordering-and-its-limits) stores the highest observation and its digest even on hold. Additional tests cover conflicting observations, replacement chains and interruption on either side of commit.

**A correction arrives after the read.** In a separate schedule the authority revoked support after answering. All six methods recorded the obsolete decision. A separate ordered regression test reproduces the same limit. An increasing counter cannot reveal an unseen change. Closing this window requires coordinating acceptance with the authority. Neither a second read nor an earlier acknowledgement settles what was true at an independent service's commit.

## Limits

These are selected failure cases with explicit policies and a cooperating writer model. Results do not establish the frequency of stale decisions, protection against a dishonest authority, a speed advantage, a model accuracy gain or buyer demand. Use the [integration guide](checkpoint.md) to choose an ordering contract, and keep consequential actions under independent review.
