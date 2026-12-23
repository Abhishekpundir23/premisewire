# What a second archive question can settle

**One more comparison guaranteed an answer in 117 of 225 open cases.**
In the other 108, two possible replies proved a difference and one
left the histories uncertain. No alternative pair could guarantee
resolution in those cases. These are evidence histories for a single
build attempt. The build verdict stayed unchanged.

For example, both desks saw three checks pass. One desk recorded a
single save for all three, while the other kept only its opening and
closing snapshots. The snapshot desk confirmed it first saved checks
1 and 2 together. Ask that desk about checks 1 and 3. A tie proves
all three arrived together. Either other answer proves a difference.
The second lookup discloses one new position, for check 3.

## Which question to ask

The [plan](PLAN.md) reused all 225 unresolved complete answers from
the [first study](../build_answer/RESULTS.md). For each case the
[reference](reference.py) tried every pair whose order still varied
at either desk. It ranked questions by how many replies settle the
comparison, then by how many pairs of histories they settle, then by
how few new positions they reveal. The baseline takes the first
available pair by job number, with the left desk first on ties.

| Policy | All three replies settle | Two settle | One settles | None settle | New positions |
| --- | ---: | ---: | ---: | ---: | ---: |
| First available | 91 | 123 | 0 | 11 | 308 |
| Ranked | 117 | 108 | 0 | 0 | 312 |

Positions count distinct jobs per desk beyond the two already read,
once per case. A second row always contains two fields. Reading all
first-save positions at both desks would settle all 225 cases and
disclose 1,064 more positions. This full-history baseline reads even
positions whose order the captures already establish.

Each complete reply category gets equal weight below. All 225 cases
contribute three trials each. The distinct subset counts each trusted
context and first relation once.

| Cases | Policy | Proved same | Proved different | Uncertain | Guaranteed cases |
| --- | --- | ---: | ---: | ---: | ---: |
| 225 | First available | 91 | 428 | 156 | 91 |
| 225 | Ranked | 117 | 450 | 108 | 117 |
| 199 distinct | First available | 78 | 380 | 139 | 78 |
| 199 distinct | Ranked | 98 | 398 | 101 | 98 |

## Ask the other desk or change jobs?

Only nine cases allowed both the original pair at the other desk and
a new pair. Asking the other desk about the original pair settled
18 of 27 replies. Even the best new pair settled zero. All nine are
variations of two desks missing the intermediate saves of three jobs.
Two conflicting answers disprove a match immediately. Two consistent
answers can still hide different orders for the third job.

In 42 cases the original pair was the only option, and in 174 only
new pairs were available. The ranked policy made the following choices.

| Second question | Cases | Guaranteed | Settled replies | New positions |
| --- | ---: | ---: | ---: | ---: |
| Other desk, original pair | 51 | 42 | 144 / 153 | 102 |
| Same desk, one shared job | 138 | 58 | 334 / 414 | 138 |
| Other desk, one shared job | 17 | 17 | 51 / 51 | 34 |
| Same desk, disjoint jobs | 19 | 0 | 38 / 57 | 38 |

## Count compatible pairs of full histories

For the 224 cases with up to six jobs, enumerate all save orders
consistent with each desk's observations and the first answer. Weight
each second reply by the number of pairs of orders that imply it.
Checking the full vectors of save ranks recovered all enumerated
orders without collisions. The 16-job control uses an independent
count after combining its first tied pair into one item. It contributes
only to the case and reply comparisons above.

| Policy | Equal identified | Different identified | Equal left open | Different left open |
| --- | ---: | ---: | ---: | ---: |
| First available | 91 | 1,918 | 427 | 466,780 |
| Ranked | 117 | 261,550 | 401 | 207,148 |
| Full histories | 518 | 468,698 | 0 | 0 |

One six-job example accounts for 465,975 of 469,216 pairs. Its ranked
question settles 259,200 pairs and the first available settles none.
Excluding this example, the policies settle 2,467 and 2,009 respectively
out of 3,241. Neither weighting estimates the chance of resolving a
customer's case.

## Verify both records

Each runtime reproduced and verified 900 plans and 900 answers. These
include 675 complete replies and 225 missing-position controls. Every
incomplete reply preserved the first finding. Each trial used two
independent permissions and concrete histories realizing both replies.
Alternative replies can require a different first position, so each
trial starts with a fresh first row and grant. The counts use relative
order only.

Python and Node.js each refused all 2,700 checks with a replacement
revision under the original permissions. We changed the first record
before use, the second before use, or the first between its two reads,
900 times each. The test assumes trusted permission sources. It does
not measure archive availability or provide an atomic read across
services.

Run locally with Python 3.11+ and Node.js 22+.

```sh
PYTHONPATH=src python3 -m experiments.build_followup
```

Canonical bytes exclude framing and the two grants. Hashing includes
one LF after each packet in [fixture order](PLAN.md).

| Stream | Bytes | SHA-256 |
| --- | ---: | --- |
| Plans | 442,088 | `d5c35fe268cdc9155dfca1bce5e2eef11b990c75f0e50c401bf83eec948bf3fc` |
| Answers | 266,269 | `a4f8ba00a22aa806ca5dbf9226748b78f94aa9400ff8fb37fea1065ce4840cca` |
