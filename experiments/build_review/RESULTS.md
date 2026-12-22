# What can two build histories establish?

Both desks saw the same three successful jobs at the end. QA published
each pass separately. The release desk has only the opening and closing
snapshots. There are 13 possible ways the release desk could have grouped
the three job results. One matches QA. Every possibility leads from unknown
to passing. **The verdict histories agree. The evidence histories may differ.**

## Planned comparison

The [plan](PLAN.md) fixed 256 pairs from four sets of job outcomes and
17 additional controls. We used two implementations of the general journal
comparison and a [standalone script](direct.py) for this specific build policy.
The script assumes ordered, valid captures with matching identities under a
single attempt. It computes the answers directly from job conclusions.

Every pair in the matrix had the same closing evidence on both sides.
Inferring an identical evidence history from those endpoints alone would
have missed **68 definite differences** and given an unjustified match
on **90 ambiguous pairs**. The other 98 pairs were definite matches.
The 256 pairs reuse a small number of histories. These counts describe
the fixtures and cannot predict the rate of incidents on a team.

| Sample | Question | Same | Different | Uncertain |
| --- | --- | ---: | ---: | ---: |
| Matrix, general reader and script | Verdict | 256 | 0 | 0 |
| Matrix, general reader and script | Evidence | 98 | 68 | 90 |
| Controls, general reader | Verdict | 11 | 3 | 3 |
| Controls, script | Verdict | 14 | 3 | 0 |
| Controls, general reader and script | Evidence | 3 | 9 | 5 |

Four controls exceeded the general limit of 256 schedules on one or both
desks. In one, a failure had arrived at only one desk. The different closing
values settled both questions. In the other three, **the script could safely
confirm a verdict match that the general reader withheld**.

## Change made after the planned comparison

Five passes between two snapshots permit 541 schedules. A simple property
of this policy avoids enumerating them. A job can add one decisive fact
and cannot withdraw it. Once any required job fails, the failure stands.
A passing verdict requires every job to have passed. The closing verdict
therefore determines the whole sequence of verdict changes from unknown.
This reasoning would be unsafe for a policy with withdrawals or across
attempts.

We added an `exact` field for this single-attempt calculation after seeing
the results. Both readers still include the original `analysis` with its
limit. On replay, the new field matched the script's two answers and three
counts on all 273 pairs, recovering those three verdict matches. This is
a **regression check on the original examples**. See the [separate exhaustive
check](COUNTS.md) for additional coverage.

The local script counts ways of extending observed sets of completed
results. For each gap, choose a nonempty subset of new jobs to publish
first, then repeat on the rest. Every shared history must contain all the
sets from both desks, in inclusion order. A recorded commit sequence fixes
the entire sequence of sets. The [small reference test](../../tests/test_build_review_study.py)
independently assigns save numbers and checks this calculation across the
three-job matrix.

## Work required from saved captures

Start with the same ordered files and knowledge of which desk recorded
each publication. Count executable invocations after installation and
exclude initial data collection and transport. The study ran the commands
on disk for the repeated-poll and late-failure examples.

| Workflow | Invocations | What the caller supplies |
| --- | ---: | --- |
| Run the local script | 1 | Trusted, compatible histories and the desk modes |
| Compare in PremiseWire with an existing context | 1 | Two histories and a trusted context |
| Establish a context and compare | 2 | The collector runs `pin-build` once, then the reviewer runs `review-build` |
| Also check the handoff independently | 3 | A second reader supplies its own histories and context to `review-build --verify` |

For an application that already checks its own data and needs only these
answers, the script is sufficient. It provides no context validation or
independently checked handoff. The [PremiseWire commands](../../docs/build-review.md)
add those checks. Neither path required an operator to write a policy or
set up a database. We did not measure integration time, maintenance cost
or willingness to pay.

## Reproduce the study

Run from the checkout. The standalone example uses only the standard
library once the three fixture captures exist.

```sh
d=$(mktemp -d)
PYTHONPATH=src python3 -m examples.build_review_demo "$d"
python3 -I experiments/build_review/direct.py --left-commits \
  --left "$d/start.json" "$d/unit.json" "$d/final.json" \
  --right "$d/start.json" "$d/final.json"
```

For this two-job example expect a matching verdict and uncertain evidence,
with one left sequence, three right sequences and one in common.

```sh
PYTHONPATH=src python3 -m experiments.build_review
```

Python 3.11 with Node 22 and Python 3.12 with Node 26 produced identical
study JSON. Each reader rejected all 1,110 planned invalid checks and
273 additional alterations to the exact counts. Each negative CLI run
exited 2 with an empty report. The final packets totaled 474,908 bytes
and the trusted contexts totaled 190,061 bytes, excluding the original
capture files.

The study concatenates packets in fixture order with a single LF after
each for hashing. Removing only the new `exact` field still reproduces
the original SHA-256
`24a51e7d183629ca16822791ba04e2d0f4cfbeaa606f2f582e1c033958e81241`.
The final SHA-256 is
`0b8bef903e76df2b060bb7c78eb488fce84b1494fef4d34ebe6b493c3e2a18bc`.
