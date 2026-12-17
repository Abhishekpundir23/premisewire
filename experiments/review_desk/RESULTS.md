# What does a premature acknowledgement hide?

In one scripted release, the host prepared 20 rows and the reviewer saw five. Saving all 20 at preparation hid 15 fresh flags when the reviewer returned. Persisting only the displayed subset caught all 15. In other scenarios the desk sometimes repeated a flag when it could not confirm delivery.

## Replay the study

Run from the checkout with Python 3.11 or later. No external service is required.

```sh
PYTHONPATH=src python3 -m experiments.review_desk --details > desk-study.json
```

The report includes per-visit rows, visible subsets, acknowledgement outcomes and aggregate counts. The SHA-256 including the final line feed is `970aee3a3803c891b8ec044cc4af2ed2a21694c8d237afcbf265cbc8518a0c72`. Omit `--details` for the summary. [Explore a two-reviewer example](../../docs/review-desk.md).

## Results

Ten schedules prepared 162 rows. Of 136 visible rows, the reference identified 67 with new activity, 68 unresolved without fresh activity and one clear. An unflagged open item remains visible. A missed flag hides the fact that it needs a fresh look.

| Method | Flags | New activity missed | Repeats | Wrong-reviewer writes |
| --- | ---: | ---: | ---: | ---: |
| Mark all prepared rows | 43 | 24 | 0 | 0 |
| Accept acknowledgements in arrival order | 73 | 1 | 7 | 1 |
| Confirm current tickets | 74 | 0 | 7 | 0 |

- **Preparation** recorded all rows before delivery. Of the 24 missed flags, 15 concerned the partial page, five concerned the two reviewers and two each concerned changed access and a replacement note.
- **Arrival order** saved every arriving record for its named recipient. One acknowledgement meant for Alice went to Bob. This hid a new flag on Bob's first actual display. This comparison deliberately omits ownership and freshness checks. A host that already checks both may do better.
- **Confirmed tickets** repeated three flags after dropped requests, one while a prior request was still pending and three after a build advanced before the acknowledgement arrived. A retry after a successful write and lost response produced no repeat flag.

The SQLite host saved 74 rows and recognized 54 duplicate acknowledgements. Three rows were dropped before reaching it. Five rejected deliveries contained nine rows in total. Six belonged to earlier publications, one had superseded access, one referenced a replaced note and one belonged to a different reviewer. The [process tests](../../tests/test_review_desk_workers.py) separately interrupt preparation, a partially executed confirmation and a successful confirmation before its reply. [Cross-language tests](../../tests/test_review_desk_node.py) cover overlapping Python and Node.js workers.

## Method and limits

The simulated builds include passing and failing attempts, missing evidence and recovery. Each schedule starts with its own temporary v2 SQLite store. The publisher applies the observed history. A new desk handle prepares or confirms rows using that same file. The study checks that the published head is unchanged after each desk operation.

The job-based [review reference](../review_updates/RESULTS.md) computes the action and attention from required job facts, original receipt, selection, access and simulated display history. It knows which rows really appeared, even if the host never received confirmation. The study checks the actual desk decisions separately against the record of successful confirmations. It then counts discrepancies with actual simulated visibility. All three methods use the same schedule and review rules. The first two are software comparisons using in-memory records. The third exercises the actual SQLite code.

These schedules intentionally include unusual deliveries and overlapping views. They measure the consequence of a particular ordering. They cannot establish production error rates, human understanding, review time saved or willingness to pay. The desk requires authenticated reviewer identities and explicit versioned permission updates from its host.
