# How much work does one correction require?

A release service watches 16 targets with two rules each. Withdrawing one target's test result required checking **2 of 32 rules**. Withdrawing the approval they shared required all 32. Replacing a passing result with another passing result changed one receipt without changing a verdict or running a rule.

A saved watch is useful when the receiver already verifies a journal and needs many answers after a small correction. The trusted application was fastest on these fixtures. In a deliberately deep chain with repeated reversals, even full replay beat the watch.

## Paired histories

The [study](./__init__.py) takes the 60 [transfer fixtures](../transfer/cases.json) in their original order. It watches every input and derived atom, including both sides of disputed questions. It enumerates all 445 partitions into publications. For a partition of `k` publications, each of the `k` possible openings leaves at least one new publication. This includes starting from empty. For each opening the experiment also removes each single boundary inside the new interval in turn. The adjacent publications become one gap with known endpoints.

The [reference](reference.py) uses a [recursive dictionary evaluator](../transfer/checkers.py) at each observed position. It filters active IDs to a question's full dependencies, checks those IDs and statuses against a fresh receipt, and derives findings from the sequence of observations. It compares these findings and individual changes with `Journal.visibility`. For both PWJ1 and PWC1 it then checks the complete watch report and exact opening and closing receipts. A second pass carries the updated watch forward after every save in all 445 complete partitions. It alternates encodings at each publication, checks every intermediate receipt and compares the accumulated work and steps with one delivery. This comparison covers published changes. The hypothetical positions inside a publication are available only in the full visibility report.

| Quantity | Complete | One missing boundary |
| --- | ---: | ---: |
| Intervals | 1,182 | 1,227 |
| Questions across intervals | 7,484 | 7,779 |
| Observed steps including gaps | 2,409 | 2,535 |
| New events | 3,636 | 5,070 |
| Verdict changes across steps and questions | 5,041 | 6,304 |
| Changes in evidence alone | 1,861 | 1,947 |
| Questions with a confirmed return to an earlier verdict | 175 | 127 |
| Unresolved findings | 0 | 23,619 |
| Rules checked by the watch | 10,687 | 11,803 |
| One full pass over relevant rules per step | 13,663 | 14,441 |
| New receipt facts hashed by the watch | 3,135 | 4,342 |
| Facts hashed across fresh closing receipts | 10,553 | 11,237 |

All 15,263 question results agreed in each encoding. Each row counts the same interval once across encodings. The two columns contain different, overlapping sets of intervals. The gap column has 31,116 findings, four per question. A question with equal endpoints can still have unresolved findings. Repeated measurements of one history give no estimate of the frequency of corrections in production.

On complete intervals, the watch skipped 21.8% of the rule checks in the full-pass count. In 359 of those intervals it checked every relevant rule. The baseline counts each rule once per publication across all goals. The watch counts each rule of a watched head when any direct input changed status. The reference derives these counts from consecutive dictionary results.

Receipt fact hashing fell by 70.3% on complete intervals. Separate closing receipts can hash the same active fact once for each question. The watch hashes each new relevant assertion once, even when the same publication withdraws it. In two complete intervals this required more hashes than rebuilding closing receipts. These counts exclude opening setup, journal verification, policy identifiers and cache checks. They measure different operations from wall time.

## A release under correction

In the [release fixtures](releases.py), every target needs an individual test and shared approval. A blocker opposes every release. Each row starts from the same passing state. The long case adds 1,015 previous blocker and withdrawal pairs within the opening publication, reaching 2,048 events at close.

| Update | Questions | Rule checks | New fact hashes | Verdict changes | Evidence changes with unchanged verdict |
| --- | ---: | ---: | ---: | ---: | ---: |
| Withdraw the only watched target's test | 1 | 2 | 0 | 1 | 0 |
| Withdraw one test | 16 | 2 | 0 | 1 | 0 |
| Withdraw shared approval | 16 | 32 | 0 | 16 | 0 |
| Replace one test in a single save | 16 | 0 | 1 | 0 | 1 |
| Add an unrelated note | 16 | 0 | 0 | 0 | 0 |
| Report and withdraw a blocker in separate saves | 16 | 64 | 1 | 32 | 0 |
| Publish both messages together | 16 | 0 | 1 | 0 | 0 |
| Withdraw one test after a long history | 16 | 2 | 0 | 1 | 0 |

Separate saves exposed a conflict and a return for all 16 targets. Removing the last byte from that delivery left the opening and receipts intact in both encodings. Subsequent complete deliveries succeeded. In the [focused tests](../../tests/test_watch_study.py), obscuring the boundary left all 64 findings unresolved. These are interrupted input checks in memory.

## Cost of one delivery

Median microseconds per update, including every closing receipt, on one Apple silicon Mac with Python 3.12.13. The [timing script](timing.py) rotates the five methods through all starting positions after a warmup, with 25 measurements per method and five for the long history. It checks receipts, changes and answers outside the timers. It excludes preparing fixtures, creating the wire frame, network, storage and serialization.

| Update | Trusted app | App with journal | Full replay | New watch | Saved watch |
| --- | ---: | ---: | ---: | ---: | ---: |
| One watched target | 5.2 | 22.6 | 694.8 | 79.5 | 25.5 |
| One of 16 tests | 33.8 | 51.3 | 10,552.5 | 175.7 | 44.1 |
| Shared approval | 31.1 | 47.7 | 10,583.6 | 176.3 | 55.4 |
| Replacement | 35.8 | 56.9 | 10,683.0 | 170.0 | 49.8 |
| Unrelated note | 35.5 | 51.9 | 10,505.2 | 162.5 | 38.9 |
| Separate saves | 46.2 | 73.0 | 10,574.7 | 198.1 | 81.6 |
| Single save | 35.0 | 57.5 | 10,688.7 | 176.0 | 50.5 |
| Long history | 42.7 | 226.0 | 373,441.7 | 304.2 | 68.3 |
| Deep chain stress test | 210.6 | 1,363.5 | 5,547.8 | 8,794.8 | 8,563.9 |

The trusted app starts with active facts, previous answers and trusted transaction groups. It implements the fixed release condition directly and assumes one active positive observation per input. The other four methods start with the same checked opening journal, verify the same PWJ1 update and use a separately supplied target. The app with a journal also starts with the trusted app's saved state and reads the public events and boundaries to extract incoming groups. That access materializes the old history too.

Full replay calls `receipt` and `Journal.visibility` for each goal. It repeats validation and computes additional information, including possible interior states. Its cost illustrates those API calls. A dedicated application can share the work, as the second column shows. The new watch includes constructing the watch from the journal. The saved watch already holds its rule index and current answers. A saved watch ran faster than the app with a journal on the sparse 16-target delivery and slower on the shared withdrawal. Small timing differences can change between runs.

The stress case sends 64 withdrawals of approval, each followed by a fresh approval, in 128 separate publications. A synthetic chain of 120 relay rules feeds a single release question. Every publication touched all 122 rules, totaling 15,616 checks. Full visibility evaluates many positions together using bit masks. It finished earlier than incremental maintenance here. The dedicated app knows the relays are equivalent to the original input and can skip them entirely.

## Reproduce

From the source checkout with Python 3.11–3.14, run the following commands. The full sweep needs no model, network or extra package.

```sh
PYTHONPATH=src python3 -m experiments.watch
PYTHONPATH=src python3 -m experiments.watch --details > watch-details.json
PYTHONPATH=src python3 -m experiments.watch.timing
PYTHONPATH=src python3 -m unittest discover -s tests -p test_watch_study.py
```

The detailed output including its final newline had SHA-256 `7e3ddc810ddec3ca334f7af18c670c59f0e501da6c9afe0ac201a033ac0ebf81` across all four local Python versions. The automated tests exercise a subset with four-event cases from every domain, targeted release scenarios and a shorter chain.
