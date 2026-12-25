# Experiments

These are engineering checks for a proposed product. The observations are synthetic. No customer data or production traces were used.

The [menu order study](menu_order/README.md) tests how answer order changes false and valid approvals across three checkpoints and 120 synthetic histories. It includes an [offline replay](menu_order/REPRODUCE.md).

The [blocked suggestion study](build_refusals/RESULTS.md) compares five ways to respond to 390 refusals. Checking live evidence at display matched direct local guidance. A fixed message called for a fresh review in 96 cases where the host could still give a specific next step.

In the [action selection study](build_actions/RESULTS.md), the host chose correctly on all 240 presentations. Two small models produced one valid but incorrect letter in 960 free responses. A separate six-token ranking test reached at most 47/240. Always choosing one fixed action other than read gives 48/240.

In the [two-answer refresh study](build_reopen/RESULTS.md), checking both live records returned all 96 supported replies and withheld all 576 unsupported ones. Checking both permissions while keeping a cached first record produced 144 unsupported displays. Live verification required more journal reads.

The [second archive question study](build_followup/RESULTS.md) revisits 225 unresolved answers. Ranking the next question guaranteed resolution in 117 cases. The first available question guaranteed 91 and disclosed four fewer positions overall.

In the [local worker study](build_worker/RESULTS.md), a Node.js reader matched direct Python access to SQLite on ten reviews. A cached row missed all three replacements and supplied two unsupported answers. The reader withheld its answer on three additional channel faults.

The [refresh study](build_refresh/RESULTS.md) tested 360 displays, including replacements and withdrawals during a lookup. The checked reader and a script sampling authority twice tied on all 360.

The [archive answer study](build_answer/RESULTS.md) compares an unchanged later poll with 1,794 record lookups. Complete records settled 672 of 897 scenarios. A script with the same inputs matched the two receivers.

The [archive question study](build_explanation/RESULTS.md) checks 1,024 pairs of build histories. On 299 ambiguous pairs, one question was guaranteed to resolve 108. A simple rule favoring a pair known at the other worker matched the product on every distinct case.

The [build review study](build_review/RESULTS.md) compares 273 paired capture histories with a standalone script. A [separate check](build_review/COUNTS.md) enumerates all observations of five fixed job results, including partial histories.

The [gap study](journal_gaps/RESULTS.md) checks 1,809 pairs of histories against exhaustive replay. It separates harmless missing save boundaries from genuinely ambiguous corrections and compares the results with a custom Rego application.

The [two-reviewer study](journal_comparison/RESULTS.md) checks 32 release pairs and 800 combinations of the same saved histories. It measures when comparing only final decisions or record sets is misleading and whether two local models can report the right field.

The [release review study](journal_brief/RESULTS.md) compares a log, a trusted template and a verified decision brief on 24 histories. It includes two local models, six answer orders and checks by independent Python and Node.js readers.

The [delivery choice study](journal_route/RESULTS.md) tests a fixed rule on 18 held-back histories with compression and imposed delays. The [read-only tool](../docs/journal-route.md) checks a pair of pinned SQLite journals.

The [writer prefix study](journal_prefix/RESULTS.md) checks whether a second journal can supply some records without replaying earlier history. It includes the cost of construction, gzip and a lost reply.

The [partial evidence study](journal_partial/RESULTS.md) measures inventory, replies, retries, fallback and CPU for two writers. The [read-only comparison](../docs/journal-partial.md) lets a team reproduce the byte counts on its own saved journals.

The [checked cache study](journal_cache/RESULTS.md) compares inline delivery, a list of events, a second checked journal and a journal built for the transfer. It measures initialization, updates, retries and recovery after losing the source.

The [SQLite session study](journal_session/RESULTS.md) compares the full cost of four deliveries and a retry using a persistent session, a session per call and an ordinary store. It tests competing updates, altered history and recovery.

The [batch evaluation study](watch_batch/RESULTS.md) tests a fixed selection rule on 18 new delivery schedules. It includes the cost of choosing, individual misses and an [independent Node.js comparison](watch_batch/PEERS.md).

The [watch study](watch/RESULTS.md) measures how many rules a reviewer needs to revisit when several decisions share a changing fact. It compares a running view, full replay and an application built for one policy.

The [journal study](journal/RESULTS.md) tests 737 incremental updates and 120 retries. It measures when reusing a verified prefix or an existing cache saves bytes and when filling that cache costs more.

The [visibility study](visibility/RESULTS.md) compares 6,594 ways to publish updates and 9,487 missing transaction records. It also reopens two SQLite recipients after 325 lost replies.

The [question history study](changes/RESULTS.md) compares recorded deliveries and all possible writer orders against 8,392 receipt checks. The [model follow-up](changes/READINGS.md) tests whether correct endings conceal earlier mistakes.

The [offline recovery study](catchup/RESULTS.md) tests 144 windows, four process exits and sequences of up to 32 decisions. Comparing endpoints missed 120 of 486 reviews. [Try an incomplete delivery](../docs/catchup.md) and compare full feeds with caching and deltas.

The [review ledger study](ledger/RESULTS.md) follows four notes through five decisions. Full replay, ordinary SQLite and the ledger all found 792 required reviews. The ledger also checks interrupted writes and replies. [Follow a conflict that disappears](../docs/review-ledger.md) in the offline viewer.

The [saved review study](rollout/RESULTS.md) checks 936 synthetic notes across policy changes, reruns, interruptions and withdrawals. Comparing both rules on the latest jobs alone missed 177 necessary reviews. [Try the four-note example](../docs/rollout.md) using the original evidence.

The [decision table study](tables/RESULTS.md) generates two revisions from Rego, checks each against ordinary application logic and Wire, and compares setup and read costs. A [second service](../docs/decision-table.md) can check the resulting decisions using just an approved table and trusted history.

The [mixed policy comparison](contracts/RESULTS.md) checks 192 deliveries per method across two Rego services, two Wire readers and a Wire-to-Rego handoff. [Try the rollout check](../docs/review-contract.md) on a policy pair before requesting a receipt.

The [queue comparison](policy_queue/RESULTS.md) checks the cost of answering up to 32 questions and what each reader releases if permission changes. [Replay a withdrawal](../docs/policy-queue.md) or [compare four decisions with Open Policy Agent](../integrations/opa/README.md).

The [policy exchange](policy_exchange/RESULTS.md) compares two services with a single owner on 186 synthetic handoffs. Change the review policy without changing either reader. [Try it locally](../docs/interval-policy.md).

The [interval study](interval/RESULTS.md) tests whether two local models distinguish matching pairs of builds when only one had a failure in the middle. [Compare what the reader sees](../docs/review-interval.md) across four evidence formats.

The [review renewal study](renewals/RESULTS.md) compares three ways to update an independent desk and a shortcut that misses a failure between passes. [Inspect the local costs](renewals/COST.md) or [rebuild a history from changed jobs](../docs/run-patch.md).

The [recipient comparison](recipients/RESULTS.md) runs the same 12 arrival, restart and withdrawal schedules with Python and Node.js, using JSON and A2A. [Replay a read interrupted by a withdrawal](../docs/review-receiver.md).

The [withdrawal study](withdrawals/RESULTS.md) interrupts the producer before it can send corrections. [Compare polling costs](withdrawals/COST.md) or [replay the three recipients](../docs/review-outbox.md).

The [independent desk comparison](exchange/RESULTS.md) sends a JSON offer or an A2A artifact between two processes. [Try a withdrawal](../docs/review-exchange.md) during a read or [run the SDK replay](../integrations/a2a/README.md) on a completed task.

The [delivery comparison](delivery/RESULTS.md) tests lost receipts across three processes. A [second writer](delivery/contention.md) attempts a correction during checkpoint I/O. [Try it locally](../docs/review-delivery.md) with a reviewer whose queue changes after arrival.

The [restart comparison](restart/RESULTS.md) launches separate writer and reader processes, changes the review while paused and tests whether a private handle registry is necessary. A [SQLite workflow replay](../integrations/langgraph/README.md) counts copies of answer fields left in storage.

The [reference workflow](review_refs/RESULTS.md) tests 19 drafts against the receiving host's chosen fields. The [paired menu experiment](ref_copy/RESULTS.md) compares copying values, opaque references and local aliases with two small models.

The [direction study](direction/RESULTS.md) reverses each status change and varies the order of JSON keys. Compare both local models with the [host reader](../docs/review-direction.md) on the same destinations.

The [historical reporting study](retelling/RESULTS.md) compares two local models on a timeline and an MCP result with a direct host template. [Render the checked event](../docs/review-report.md) and test what happens when a proposal invents a live verdict.

The [review tool study](review_tool/RESULTS.md) compares individual MCP replies with a checked CLI queue and a calculation from job records. [Run the local server](../docs/review-tool.md) to inspect one pending note at a time.

The [queue study](cause_queue/RESULTS.md) compares repeated explanation checks, a single shared history and local job calculations. [Try a duplicate delivery](../docs/cause-queue.md) across two reviewers who saw the same event.

The [review cause study](review_cause/RESULTS.md) compares the first relevant change with the last two observations, the selected interval and a replay of all required jobs. [Explore a handoff](../docs/review-cause.md) with different permissions and previous displays.

The [shared desk study](review_desk/RESULTS.md) compares three ways to acknowledge partial pages, retries and late replies across ten schedules. [Try the local example](../docs/review-desk.md) to compare two reviewers.

The [review updates study](review_updates/RESULTS.md) compares four ways to flag activity across 198 simulated note displays. [Explore a missed recovery](../docs/review-updates.md) without closing an open note.

The [batch review study](review_batch/RESULTS.md) checks 64 notes against job records, varies permissions and measures the cost of reading a shared history once. [Try the offline desk](../docs/review-batch.md) to inspect individual decisions.

The [routing comparison](routing/RESULTS.md) tests two local models against the same review policy. Replay 2,688 recorded calls offline and inspect how answer order affected individual notes.

The [review study](recheck/RESULTS.md) compares six ways to decide whether an existing note needs follow-up across 108 synthetic reviews. The [offline walkthrough](../docs/recheck.md) shows why a passing rerun can still change the answer.

The [incremental transfer study](feed_delta/RESULTS.md) accounts for compressed messages, replies and recovery across 36 schedules. [Explore the comparison](../docs/feed-delta.md) to see when sending new observations costs more than a complete history.

The [delivery order study](observer/RESULTS.md) compares four ways to handle late evidence across 31 schedules. The [offline replay](../docs/observer.md) shows an old pass hiding a failure and a delayed outage hiding a recovery.

The [evidence revision study](tracked/RESULTS.md) compares five ways to handle updates when the source changes between reading and committing. Try [the offline walkthrough](../docs/tracked.md) to see where two stale answers still escape.

The [shared turn comparison](turns/RESULTS.md) measures duplicate reads, obsolete answers and recovery work under 15 interruptions and controls. It includes a separate check of what a narrower grant costs.

The [clarification trial](clarify/RESULTS.md) compares a direct selection with one focused follow-up on 64 conversations. An offline explorer shows how a correction, caller choice, grant and changed evidence affect the answer.

The [separate judgment study](intent/RESULTS.md) compares the four-option menu with asking three binary questions. Its offline review exercise lets you decide first, then see where you agree with a reader on the wrong request.

The [scope study](scope/RESULTS.md) tests whether two local models can choose which evidence to request. It pairs prose and typed options in four orders, then replays the choices under four grants. An offline explorer shows every choice.

The [refresh study](../docs/refresh-results.md) checks 137 three-capture sequences and compares reusing evidence with a restart and two pinned updates. It measures disclosure, transfer size and simulated review routing when evidence changes again.

The [challenge study](../docs/challenge-results.md) measures which observations settle disputed release claims. It checks 146 synthetic comparisons, two encodings and a conventional update that rebuilds the entire capture. A separate aggregate reports replay on this project's own CI history.

The [paired trial](../docs/trial-results.md) tests two reviewer assignments, incomplete answers, correction histories and missing timings. A separate calculation checks workload balance across 28,628 run-size combinations.

The [release pilot](../docs/pilot-results.md) compares four readers on a frozen sample. It tests whether the report flags every deliberately incorrect verdict and citation without supplying any human timings.

The [brief study](../docs/brief-results.md) replays the 1,440 frozen current choices through five display policies. It also checks 324 controlled claim changes and compares local execution costs.

The [temporal study](temporal/RESULTS.md) pairs two questions about the same saved review. It counts how often each of two local models reuses obsolete evidence, even when given the checked answers. An offline explorer shows the underlying observations, summaries and every menu rotation.

The [acceptance study](../docs/acceptance-results.md) interleaves corrections and commits, compares a second read with three transactional checks and replays lost responses from an archive.

The [checkpoint study](../docs/checkpoint-results.md) compares six ways to handle a lagging recipient, then tests out-of-order answers and corrections that arrive after the authority responds.

The [delayed reply study](../docs/late-results.md) delivers two replies in reverse order and measures stale citations, missed evidence changes and needless rechecks. A second panel tests missing sources and two kinds of recovery.

The [receiver study](receiver/RESULTS.md) compares two local checkpoints on 60 downstream decisions, four inputs and six answer orders. Rebuild the offline explorer to inspect each input, the answer menu and the prescribed step. Both deterministic readers matched every authored label.

The [five-agent comparison](../docs/network-results.md) tests 360 pairs of histories against independent replay. It tracks stale receipts separately from verdict changes and missing decisions.

The [rerun study](../docs/rerun-results.md) compares the workflow conclusion, a dictionary of required jobs and the language across 1,152 pairs of attempts and 11 pairs within an attempt.

The [held-out policy comparison](transfer/RESULTS.md) tests two checkpoints on 60 new reviews, including explicit withdrawals and inconclusive reports. It includes a standalone interactive error analysis.

The [review benchmark](../docs/review-results.md) counts which reports a reviewer needs to inspect, including cases with unavailable sources. The [retrospective](../docs/review-transfer.md) replays the frozen model drafts and measures how many wrong labels remain unchecked when the verdict is already settled.

Other comparisons cover [model controls](paired.md), [compact transport](../docs/transport-results.md), [interrupted transfers](../docs/recovery-results.md) and [adaptive questions](../docs/questions-results.md). The first two studies follow below.

## 1. Can a small model maintain a release decision?

We ran [Qwen3 1.7B MLX 4-bit](https://huggingface.co/Qwen/Qwen3-1.7B-MLX-4bit/tree/21457c6f51ed54a7c16e988c0844db973815c137) locally on Apple Silicon. Four sources report on three conditions. Each source is absent, positive or negative. We enumerated all 81 combinations and added 20 cases where a source withdrew a prior report. An independent truth table in [local_trial.py](local_trial.py) supplied expected labels. We repeated the same cases using different wording.

| Method | Initial correct / 101 | Reworded correct / 101 | Invalid cases, initial / reworded | Unsupported releases recommended, initial / reworded |
| --- | ---: | ---: | ---: | ---: |
| Model reads all notes and policy, chooses one verdict | 27 | 44 | 0 / 0 | 6 / 7 |
| Model infers claim, negative claim or withdrawal, then rules | 8 | 6 | 93 / 95 | 0 / 0 |
| Host supplies event type, model classifies yes/no, then rules | 101 | 101 | 0 / 0 | 0 / 0 |
| Always answer refuted | 68 | 68 | 0 / 0 | 0 / 0 |

See [initial observations and per-case results](initial.json) and [reworded results](paraphrases.json). Each set contains 6 supported, 27 unknown and 68 refuted cases. Invalid answers count as incorrect. In the second method a predicted withdrawal with no earlier claim is invalid. Zero false recommendations from a system that usually fails to answer is uninformative.

### What changed during development

The first unconstrained run allowed four generated tokens and required the entire response to be a single letter with an optional period. It produced 101 invalid direct answers and 99 invalid replay answers. We dropped that scoring method. The reported trial compares the model's logits for the allowed single-token choices under an identical short answer prefix. Thinking mode was disabled. We added the typed arm after seeing the three-way classifier repeatedly mistake negative claims for withdrawals. The second wording set was created after the typed prompt was fixed.

### What follows

The strongest result depends on a host that already knows the source, subject and operation. The model only classifies eight distinct statements per wording set, caching labels across all combinations. The host handles withdrawals. The cases reuse the same rules and truth patterns, so they are highly correlated. A [paired control](paired.md) confirmed that a hand-coded function over exactly the same predictions matched all 404 outcomes, including the invalid ones. The comparison mixes task decomposition, additional metadata and the interpreter. It cannot isolate a model improvement, estimate accuracy on new jobs, or establish efficiency per token.

Use structured fields directly when available. For free text, test abstention and human review before allowing claims into the shared log. A yes/no classifier will also choose an answer for an ambiguous report. Before external deployment, compare against a competent application-specific baseline on held-out histories from multiple teams. Measure wrong positive decisions, missing corrections, human review time, total tokens and latency.

### Reproduce on Apple Silicon

The optional model trial downloads about 900 MiB. No weights are in this repository. The runtime itself needs none of these packages.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install . mlx==0.32.5 mlx-lm==0.32.2 transformers==5.27.1
python experiments/local_trial.py > run-initial.json
python experiments/local_trial.py --paraphrases > run-paraphrases.json
```

Use `--local /path/to/pinned/snapshot` for offline inference. Check the snapshot revision yourself when supplying that option. The experiment records the expected revision. Hardware and numerical differences can affect predictions.

## 2. How much data crosses the wire?

Run `python experiments/traffic.py` with the package installed. One producer alternates assertions and withdrawals for 100 deliveries to one consumer. After every delivery we check that the two history digests agree.

| Transfer strategy | Total uncompressed UTF-8 bytes |
| --- | ---: |
| Full JSON packet at every step | 854,312 |
| Full compact source document at every step | 194,262 |
| Incremental packets | 44,249 |
| Return checkpoints for incremental packets | 8,012 |
| Incremental total in both directions | 52,261 |

Incremental transfer used 93.9% fewer bytes than repeatedly sending the full JSON history, and 73.1% fewer than replaying the source. This measures one growing log with a shared policy. It excludes network framing, retransmission, encryption, compression and the initial policy transfer. Sending one small raw event may cost less than our envelope. These are byte counts, not model token savings.
