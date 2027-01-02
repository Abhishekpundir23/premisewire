# PremiseWire roadmap

The product question is whether a team can keep multiple assistants in agreement as evidence changes, with less effort than it spends reconciling separate logs. The research question is whether reusable reasoning operations let small models delegate precise decisions to a reliable shared representation.

## What works in 0.92.0

- A [full report menu](docs/report-menu.md) lets a person confirm a current answer or decline. A desk can also [ask a short question](docs/report-focus.md) and [add the remaining reports](docs/report-append.md) without moving the first choices. Both Python and Node.js verify the screen and the confirmed position and name against current permissions.

- A [correction panel](docs/correction-panel.md) keeps independently readable sections separate. The host can withdraw one section while still showing permitted reports.

- A [correction group](docs/correction-group.md) checks up to 32 distinct approvals at one publication with one host decision covering all grants. The Python reader can fetch one update for the panel and Node.js verifies the exact group bytes independently.

- A Python assistant can [verify an approved correction once](docs/prepared-correction.md) and reuse that edit for a session. Each request checks the live publication and grant and counts the current reports. The peer packet is unchanged.

- The optional [Python observer](docs/replica-observer.md) reuses the last checked source journal while SQLite reports no change. A new commit triggers a fresh read. The host can revoke access independently.

- A second assistant can [display the latest authorized answer](docs/correction-answer.md) and distinguish it from the result at correction time. The Python reader can retrieve one missing journal update and reopen it after restart. Node.js independently checks the answer and report counts.

- A writer can [approve a reviewed correction](docs/correction-edit.md) with new evidence, publish it in one commit and recover a lost confirmation after restart. Python and Node.js can verify its effect independently.

- The [ordered driver](docs/correction-turns.md) preserves host-declared dependency order across callers in one outbox. A host can allow one or two independent follow-ups ahead of a waiting ordinary head.

- A [durable sender](docs/correction-outbox.md) retains unconfirmed submissions and retries explicit refusals for lack of space. A [group save](docs/correction-batch.md) takes up to 64 replies together and checks the exact retained packets after a lost result.

- The [local receiver](docs/correction-receiver.md) limits unfinished work per caller, rotates among ready callers and checks the live host action before submitting to the durable queue. A busy response leaves the sender responsible for retrying.

- A reviewer [recovering lost confirmations](docs/correction-retry.md) can verify saved replies in a read transaction. A miss goes through the original writer and repeats all checks against current state.

- The optional [PWS1 binary frame](docs/correction-frame.md) carries a complete routed correction reply in 40–137 bytes. Python and Node.js restore the original JSON envelope before verification. JSON remains the default.

- A [local SQLite queue](docs/correction-queue.md) records one final correction choice per conversation. Python and Node.js attach the original conversation and stage to each reply. Python rechecks the live grant, returns the same entry number after a retry and keeps identical conversations separate.

- Python and Node.js can [expand a correction menu locally](docs/correction-expansion.md). When both hosts have the journal, the writer can keep the first two rows in place and choose one of their active claims or None. The final reply refers back to the original Show all action.

- A [clarification menu](docs/correction-choices.md) offers two active claims or the complete list. Python and Node.js verify the exact displayed IDs, original request, explicit selection and current display grant. The host retains control of evidence and any later changes.

- A [correction proposal](docs/correction-target.md) lets two readers verify the exact active assertion a writer could correct or ask for clarification. The writer still needs to confirm which assertion they meant.

- A [checked explanation](docs/build-refusals.md) can tell a reviewer why a suggestion was blocked. A stale or withheld review gives the same generic message regardless of the earlier comparison.

- A [read-only action menu](docs/build-actions.md) checks a proposed next step under current permissions. The host can also choose directly without running a model. The [SQLite demo](examples/build_actions_demo.py) covers corrections, renewed approvals, withdrawals and stale menus.

- A [build explanation](docs/build-explanation.md) locates the first definite conflict or points to two jobs in one local capture interval. Python and Node.js verify the hypothetical examples and all three conditional results. The [optional A2A adapter](integrations/a2a/EXPLANATION.md) carries the packet between two local readers.

- [Build review](docs/build-review.md) compares two ordered histories of GitHub checks without requiring the caller to create a policy or database. Python and Node.js can separately verify each capture, its order, the selected jobs and the comparison. The reader counts possible evidence histories for all 16 jobs even if the general gap analysis reaches its limit.

- When records survive but save boundaries are missing, [gap analysis](docs/journal-gaps.md) checks every allowed grouping of the relevant events within a limit. It leaves the original comparison intact and distinguishes a certain match from a possible one.

- Two reviewers can [compare what they saw](docs/journal-comparison.md) under the same policy. Python and Node.js locate the first recorded disagreement, identify missing or incompatible records and preserve uncertainty. The CLI reads two SQLite histories without changing them.

- A [decision brief](docs/journal-brief.md) lets a second agent check a recovery, gap or replacement of evidence against its own copy of a pinned history. Python and Node.js verify the same bytes. The CLI can show the checked result without changing the desk.

- A reviewer can [compare delivery choices](docs/journal-route.md) on two pinned SQLite histories without sending the inventory. The tool checks both replies, retries and compressed transfer costs.

- A second checked journal can supply [part of a handoff](docs/journal-prefix.md) in Python and Node.js. A Python desk can save the result atomically, reopen the database and retry the delivery without duplicating a save.

- [Batch evaluation](docs/watch-batch.md) processes all recorded publication endpoints together in Python and Node.js. A reviewer can select the method automatically or force either method while retaining identical reports and receipts.

- A [watch](docs/watch.md) maintains several decisions and their active evidence after each verified update. Python and Node.js distinguish changed answers, replacement evidence and unresolved gaps. The CLI can recover an interval from a saved journal.

- A [receiver journal](docs/journal.md) lets a second reviewer check new evidence and publication boundaries from a saved pin. Python and Node.js can exchange both updates and cache instructions. A Python reviewer can keep its verified history in SQLite.

- [Receiver histories](docs/visibility.md) record which decisions became available after SQLite commits. Python and Node.js check reported conflicts and reversals, including cases where the grouping is unknown.

- [Question histories](docs/changes.md) distinguish recorded changes from possible ones. Python and Node.js independently count and replay answers across writer orders, including changes to the evidence alone.

- [Offline recovery](docs/catchup.md) checks 2–32 consecutive decisions under current permission. The receiver saves one final queue without exposing intermediate states.
- A [review ledger](docs/review-ledger.md) keeps changed answers open across restarts and reversals. A Node.js peer can send full decision stamps to a Python or CLI receiver.
- A writer can send the same history from Python or Node.js in JSON or PWB1 binary. A Python replica can check and merge an incremental transfer atomically.
- The engine can show why a goal holds, identify unresolved inputs and evaluate every individual withdrawal without modifying the record. MCP clients can inspect a bounded summary.
- A reviewer can [inspect draft reports](docs/review.md), defer uncertain readings, see which edits change a verdict together and share the outcome with a read-only agent. Drafts stay outside committed history.
- An agent can [explain a changed decision](docs/reruns.md) and pass a GitHub checks comparison to Python or Node.js for independent verification against trusted captures.
- A [challenge](docs/challenge.md) lets two agents resolve only the fields they dispute. Python and Node.js check the same selected job evidence in JSON or binary against a trusted observation.
- A [refresh](docs/refresh.md) lets the receiver reconstruct a current challenge from selected new evidence and a prior exchange. It reports which fields changed and withholds the replacement if either freshness observation fails.
- A [confirmed read](docs/scope.md) checks that the agent asked for exactly the fields the caller selected. Python and Node.js also enforce the host grant before opening evidence.
- [Three judgments](docs/intent.md) about the current verdict, receipt currency and ambiguity produce a standard field request. The CLI, Python and Node.js withhold a proposed action on any unsure judgment.
- A [single clarification turn](docs/clarify.md) binds a reply to both captures and the opening choice. Python and Node.js reject a second attempt on the live handle. An update while the caller decides withholds the answer.
- A [shared clarification store](docs/turns.md) lets Python and Node.js workers compete for the same question. It records the winning claim, prevents a duplicate read after restart and withholds answers to replaced turns.
- A [tracked turn](docs/tracked.md) checks a case's published revision at claim and again when committing the answer. A later status query distinguishes a historical decision from its current publication.
- The [offline run observer](docs/observer.md) verifies a trusted series of GitHub checks in Python or Node.js. A Python publisher handles missing or delayed deliveries, repeats and outages in the same SQLite file used by both workers.
- An [incremental run feed](docs/feed-delta.md) lets a collector send only the observations after a receiver's acknowledged history. Python and Node.js can reconstruct the full target. The publisher checks the committed history again before advancing the case.
- A [run patch](docs/run-patch.md) preserves ordered evidence using only changed jobs and workflow observations. Python, Node.js and the CLI distinguish a verdict change, new proof, job metadata, workflow completion and recovery from an outage.
- The [interval checker](docs/review-interval.md) separates a current pass, an uninterrupted pass and an unchanged citation. Python and Node.js can exchange and reverify executable statements about recovery.
- A [rollout report](docs/rollout.md) checks an earlier decision against its exact history prefix, identifies changed answers per saved note and renews unchanged notes under current approval.
- An [approved table](docs/decision-table.md) lets a second service check release decisions from one Rego source. The comparison command groups the exact changes between revisions.
- [Review contracts](docs/review-contract.md) let a Wire reader check a decision computed by a separate Rego service. A local preflight compares 27 fact combinations before a rollout.
- A [policy queue](docs/policy-queue.md) lets agents check up to 32 questions from one history under a single reviewer's current approval. Both readers withhold every answer if that approval changes during the check.
- Agents can share one [review policy](docs/interval-policy.md), evaluate it independently and compare a JSON decision, executable program or 32-byte stamp.

- A [review check](docs/recheck.md) in Python, Node.js and the CLI compares only the fields a note covered across every observation since it was written. It cannot issue a fresh answer.
- A [release desk](docs/review-batch.md) checks up to 256 notes against one verified history. The CLI, Python and Node.js preserve separate permissions, confirmations and original receipts.
- [Review updates](docs/review-updates.md) distinguish a repeat from fresh activity since each note was last shown. A trusted host can exchange display checkpoints between Python, Node.js and the CLI.
- A [shared review desk](docs/review-desk.md) issues tickets for one reviewer and published build. Python, Node.js and the CLI confirm just the rows shown, including retries after a lost response.
- Two agents can [explain the first change](docs/review-cause.md) after a particular reviewer's last display. Python and Node.js readers independently check the event, the permitted fields and the display context. The Python desk also checks that the ticket is still pending.
- A trusted host can [check a queue of explanations](docs/cause-queue.md) against one build history in Python or Node.js. Each packet keeps its own context. If any result differs or a pending ticket changes during verification, the desk returns no rows.
- A coding assistant can [ask why one note changed](docs/review-tool.md) over local MCP. Its host chooses a single reviewer and a fixed queue. The server rechecks the current tickets before and after reading evidence. Display confirmation stays with the host.
- The host can [render the event and check a proposal](docs/review-report.md) against the pinned queue after waiting for a model. The checked text distinguishes the first event from the current build and never echoes the proposal.
- The CLI, Python and Node.js can [read one changed field](docs/review-direction.md) from the first event a reviewer missed. The result preserves booleans, omits the old value and leaves the current verdict unverified.
- [Independent review desks](docs/review-exchange.md) can compare checked reports despite different local tickets. Python and Node.js producers support JSON and a single A2A artifact. [Python and Node.js recipients](docs/review-receiver.md) can refuse withdrawn reports and recover each other’s historical receipts from the same local SQLite desk.
- A Python producer can [queue withdrawals](docs/review-outbox.md) when its authority changes, recover outstanding recipients after restart and verify each reply against the original offer.
- A host can [record one local review arrival](docs/review-delivery.md) per request and recover lost replies. Python and Node.js separate historical receipts from permission to open the report.
- A worker can [save a reference selection](docs/review-checkpoint.md) on a local POSIX filesystem. A restarted Python or Node.js receiver checks the file against a separate digest, then rechecks all pending tickets before releasing any fields.
- A drafting agent can [pass opaque references](docs/review-refs.md) for up to 512 fields. Python and Node.js check the whole report against the receiving host's selection. The host can also fill a fixed template directly.
- [Linked decisions](docs/network.md) preserve separate local policies. A coordinator can trace one correction through multiple readers, renew citations when independent evidence still supports an answer and withhold results when a source is unavailable.
- [Follow-up checks](docs/followup.md) compare a proposed step against a previously supported recommendation. Python, the CLI, Node.js and the read-only MCP server expose the same policy.
- [Delayed replies](docs/reply.md) bind a checked step to a request, a target and the evidence used at review. A second reader can test whether it still holds at delivery, including against a separately supplied checkpoint.
- A [local inbox](docs/inbox.md) tracks pending reviews across restarts. Concurrent workers can record one checked result per request, replace an outstanding review and see which evidence was current at commit.
- [Two-service handoffs](docs/handoff.md) save a notification with a local decision. A cooperating recipient checks it against its own current evidence and can answer a lost acknowledgement without repeating the effect. Node.js verifies the records independently.
- A [guarded desk](docs/checkpoint.md) can require a minimum history from an independent authority. It can track only writers allowed to influence a decision and remember out-of-order answers across failures and replacement requests.
- [An authority](docs/acceptance.md) can serialize corrections with acceptance and give a separate archive a replayable record of the exact decision revision. Python and Node.js check its evidence. The archive cannot act on a decision.
- The [time-aware reader](docs/temporal.md) checks archived reliance separately from a current publication, including changed citations, restored evidence and unanswered checks. Python, Node.js and the CLI agree on the study histories.
- A [decision brief](docs/brief.md) binds the proposed answer comparison to an independent check of the accepted record and latest publication. The reader can render a checked claim and a deterministic explanation even when the proposal is invalid. Python and Node.js agree on the wire fields. A host can serve a fixed check over MCP.
- The [model control](experiments/paired.md) found no verdict advantage over a hand-written release checker. The [transport study](docs/transport-results.md) shows where compact messages help and where cursor traffic overwhelms the gains.
- The [offline pilot](docs/pilot-replay.md) freezes a run-grouped sample, generates independent review worksheets, compares saved answers and replays individual cases. The [paired comparison](docs/trial.md) assigns opposite views to two reviewers and scores recorded attempts against a separate reference. The [paid pilot](docs/pilot.md) remains a proposal.

## Completed experiments

### 1. Correctness through interruptions

The [recovery experiment](docs/recovery-results.md) converged on the same 69 events after a dropped correction, duplicate delivery, lost acknowledgment, process state reload and an independent update. Acknowledged deltas used 5,430 bytes against 13,297 for full replay and 2,083 for a trusted append stream with weaker guarantees. The seven-event case showed no saving over full replay. Keep the acknowledgment cache for repeated updates and retain plain PWB1 for one-off transfers.

Separate tests cover concurrent receivers, an interrupted SQLite transaction, a crash after commit, stale replies after a receiver reset and a new write during a retry. A receiver can require a known source checkpoint before reading. An unannounced correction remains invisible until received. The next deployment test should evaluate how real clients advertise progress and flag unavailable writers.

### 2. Ask for the most useful evidence

Studio, Python, the CLI and MCP now suggest a next question with a concrete example of how the answer changes a decision. The [delivery sample](src/premisewire/samples/delivery.pw) shows a case where no single answer suffices. A correction reopens the decision, and an unavailable source changes what to ask next.

Across [405 synthetic reviews](docs/questions-results.md), adaptive questioning matched full replay with 945 questions against 1,620 for all open inputs, 1,035 for dependency order and 963 for the best fixed order. Asking only about missing inputs missed 33 decisive disputes. The strongest fixed baseline narrowed the improvement to 1.9%. Measure real response costs, answer frequencies and time to resolve a conflict before claiming economic savings.

### 3. Test transfer to new policies

The [frozen transfer study](experiments/transfer/RESULTS.md) covered 60 new reviews, 227 distinct reports and two local Qwen3 sizes. Both checkers agreed in all 240 comparisons. In the primary 1.7B run, extraction and rules got 30 verdicts right against 15 direct. Twelve of those 30 masked at least one label error. Merely moving the answer choices changed all 60 direct decisions. Shared mistakes survived agreement checks. Keep free-text interpretations provisional.

### 4. Review proposed observations before committing them

In [64 synthetic reviews](docs/review-results.md) adaptive inspection used 144 checks against 256 for full review. It matched every verdict while leaving 56 mistaken readings unchecked. With one writer unavailable, 112 of 208 reviews remained unresolved even after every available answer. In the [archived transfer cases](docs/review-transfer.md), checking withdrawal targets as well used 192 of 227 reports per model run. Perfect replies recovered the reference verdicts. This establishes an inspection count under fixed assumptions. Time savings and real reviewer errors remain unmeasured.

### 5. Trace a stale recommendation across CI reruns

In [1,152 synthetic pairs](docs/rerun-results.md), relying on the overall workflow conclusion missed 114 of 660 verdict changes. A dictionary keyed by job name matched every verdict and minimum explanation. In 492 pairs the answer stayed the same while the earlier receipt became stale. Python and Node.js checked the same reports across all 729 pairs of three-job states. Replaying seven first attempts from this project reproduced four previously saved receipts and rejected all 21 cross-run pairs. Real partial reruns still need validation.

### 6. Follow a correction through multiple agents

The [five-agent experiment](docs/network-results.md) covered 840 decisions with every source available. Of 612 stale receipts, 136 still carried the same verdict. A queue tracking active observations matched every review list. A further 960 decisions included 460 blocked by missing sources. Across both panels [exhaustive substitutions](tests/test_network_explanations.py) matched every explanation, including 32 cases requiring joint changes. These results measure which decisions were flagged. Both network versions were evaluated in full.

### 7. Test whether a receiving model acts on the correction

Across [2,880 local model calls](experiments/receiver/RESULTS.md) on 60 synthetic histories, the primary 1.7B comparison favored prose (103/360 correct) over compact JSON (85/360). With either rendering, the model missed every required withdrawal. Combining all six orders rarely helped. Verified follow-up and a short script over independent replay both matched all 60 authored steps. Return the step directly and keep language interpretation separate from the routing decision. No claim of performance on other models or customer cases follows from these results.

### 8. Detect recommendations that arrive late

In the [delayed reply study](docs/late-results.md), 240 of 450 older replies depended on superseded evidence. Matching only the action missed 93, while rejecting all changed network snapshots sent 185 current replies back for review. Both linked receipts and an independent active-ID queue classified every reply correctly. All methods caught the 58 positive recommendations that lost support. An additional 100 requests tested outages and recovery. A missing source blocked 50 decisions. Verification is read-only and ends at the selected checkpoint.

### 9. Record a checked reply exactly once under concurrent updates

In the [inbox study](docs/inbox-results.md), two workers competed with a checkpoint publisher across 1,000 simultaneous and 12 ordered trials. The write observer detected no duplicate completions, stale or blocked writes, lost requests or unnecessary retries. The compact checks matched full replay in 550 cases. Keeping validated context used more bytes on short histories and fewer on longer histories. A separate process test interrupted workers on both sides of commit. The guarantee ends at the local database.

### 10. Recover the handoff after a local decision

In the [handoff experiment](docs/handoff-results.md), a conventional two-sided check and PremiseWire each saved all ten eligible decisions across 13 synchronized schedules with zero duplicate, stale or blocked writes. Both recovered an earlier acknowledgement without transmitting an obsolete decision. When a correction was visible only to the sender after transmission, all six methods recorded an outdated result at the recipient. The offline example uses two independent databases and a cooperative reader.

### 11. Know when the recipient should wait

In the [checkpoint study](docs/checkpoint-results.md), all 14 eligible decisions were recorded when the desk checked only writers whose permissions could affect the goal. A fixed application matched the result with fewer bytes. Remembering the largest authority counter prevented eight outdated writes on reordered retries. A correction after the authority read still escaped every method.

### 12. Decide at the authority

In the [acceptance experiment](docs/acceptance-results.md), a correction after the second read still produced three invalid writes across 25 schedules. PremiseWire and a conventional atomic SQL implementation each recorded all 19 eligible decisions and recovered every archive entry. Comparing the entire revision also prevented invalid writes, with 12 additional retries. A correction after commit can invalidate the decision for future use. Replaying an acceptance proves only that its evidence matched at the specified revision.

### 13. Distinguish historical decisions from current reliance

The [paired study](experiments/temporal/RESULTS.md) recorded 2,880 choices on 48 synthetic histories. Both deterministic readers matched all 48 historical and current decision pairs. Qwen3 1.7B gave more correct current answers in prose (107/240) than JSON (86/240), yet repeated outdated reliance 35/90 times in prose and 24/90 with JSON. Providing both checked answers left 20/90 such errors. The models saw resolved evidence. Their choices depend on the answer menu.

### 14. Keep the checked decision intact when an agent explains it

The [brief study](docs/brief-results.md) replayed 1,440 recorded choices and 324 controlled changes. The unchecked model choices would have shown 717 wrong decisions, including 125 obsolete approvals. Requiring an exact match would have withheld 756 answers. Direct rendering, a fixed application with fallback and the brief each showed all correct claims. The fixed application was faster on prevalidated data. None of these readers can see a later correction without a new publication. A claim comparison cannot verify arbitrary prose.

### 15. Make a read-only release pilot reproducible

Across [18 eligible synthetic comparisons](docs/pilot-results.md) from nine runs, the job-by-job application and PremiseWire both matched the fixture key. Reusing the earlier decision missed 14 outdated citations. The report flagged every one of 34 incorrect fields supplied by two shortcuts. Two identity mismatches were excluded. The six held-out pairs had no refutations. Replaying 27 pairs from ten successful project CI runs found 15 outdated citations with an unchanged verdict. Node.js verified all 27 comparisons. Neither exercise measured reviewer time or willingness to pay.

### 16. Measure review work fairly

The [paired review study](docs/trial-results.md) checked the best possible workload split for 28,628 combinations of run sizes. Scripted omissions left 12 of 18 cases scorable for both methods. A reviewer-speed counterexample prompted us to withhold percentage changes when the timed assignments are uneven. Two deterministic readers agreed on 29 comparisons from 11 successful project runs. No people were timed.

### 17. Resolve disagreements with selected observations

The [challenge study](docs/challenge-results.md) matched the minimum sufficient evidence in 150 small questions. On the 18 pilot comparisons, checking just the citation needed 7 of 25 changes. The joint question needed 22. A conventional pinned JSON update used fewer bytes than the binary challenge on all 18. On 33 comparisons from 12 successful project runs, the verifier withheld all 21 late replies. In 13 cases the joint answer still held.

### 18. Recheck a late answer without repeating the whole review

The [refresh study](docs/refresh-results.md) reproduced 411 current answers and withheld all 384 checks during which a fourth capture appeared. On the same 21 late replies from project CI, refresh sent 21 job rows compared with 51 for restarting. A conventional update from A sent 51 rows but used only 690 binary bytes compared with 1,911 for refresh. The checked answers changed on eight sequences. No reviewer time was measured.

### 19. Can an agent ask for the right evidence?

The [scope study](experiments/scope/RESULTS.md) recorded 1,024 choices. On 40 held-out questions with four option orders, Qwen3 1.7B got 58/160 right with typed operations and 54/160 with prose. The rule reader got 27/40. The typed menu changed its choice on 33 questions across orders and selected unnecessary fields 92 times. Explicit selection remains the default. An inferred operation needs independent confirmation.

### 20. Reduce unnecessary requests without asking everyone to clarify

The [separate judgment study](experiments/intent/RESULTS.md) compared 1,280 local calls on 64 new messages. On 48 held-out requests the primary model made 14 overbroad proposals with separate judgments versus 26 with a menu. Correct actions fell from 22 to 10. In 11 of 15 unnecessary clarifications the two field judgments agreed with the label before the ambiguity answer overrode them. Agreement with an automated reader still admitted six wrong actions. Keep real confirmation independent of the model.

### 21. Ask one useful follow-up when the request is unclear

The [clarification trial](experiments/clarify/RESULTS.md) compared two follow-ups on 64 conversations. Qwen3 1.7B recognized 28 of 48 held-out replies with direct choices and 21 with focused wording. It recognized 11 additions with direct choices and two with focused wording. Explicit caller selection remains the default. The two explicit controls agreed with the reference on 2,048 host cases. A live handle prevents reuse in one process. The host still owns persistence across workers and restarts.

### 22. Keep a clarification closed across workers and restarts

In [15 scripted schedules](experiments/turns/RESULTS.md), all four hosts returned the seven eligible answers. Reconstructed handles repeated four callbacks. A SQLite claim eliminated duplicates but released five obsolete answers. The shared store and a claim with an independent final policy check each withheld all five. Recovering a paused owner cost one new confirmation, one load and one freshness check. The [process tests](tests/test_turn_workers.py) race Python and Node.js, interrupt a commit, kill a reader, drop an acknowledgement and stop in-flight workers.

### 23. Catch an evidence update during the final commit

Across [18 scripted schedules](experiments/tracked/RESULTS.md), the external reader returned eight answers that conflicted with published revisions. Checking a case revision before the final transaction reduced that count to five. Checking inside the transaction reduced it to zero in both the conventional per-case SQL control and the tracked store. Both still missed two source changes hidden from the reader and the observer. A global version caused two unnecessary retries for unrelated cases. [Process tests](tests/test_tracked_workers.py) verify the write lock under competition, including a publisher killed before commit.

### 24. Give a release observer a trustworthy order

On [31 scripted schedules](experiments/observer/RESULTS.md), an arrival counter moved the publication backward 28 times. Requiring each packet separately delayed 15 valid advances. The observer accepted all 45 valid advances and matched the conventional highest-position check, including the two wrong final answers when the collector and reader missed the last rerun. Questions needing another turn fell from 73 to 42 compared with arrival order. [Worker tests](tests/test_observer_workers.py) exercise conflicting histories, a publisher killed before commit, a lost acknowledgement and publication while an answer is pending.

### 25. Send only the missing observations when a reader falls behind

Across [31 short schedules](experiments/feed_delta/RESULTS.md), compressed updates saved 5,935 payload bytes and spent 5,184 more bytes on acknowledgements. On 64 consecutive attempts the total saving reached 91.8%. A lost receiver needed one extra request and a complete retry. The full and incremental readers rejected both conflicting histories. A numbered snapshot missed both. The [process tests](tests/test_feed_delta_workers.py) exercise a rollback between an acknowledgement and the next delivery, including recovery with a full feed.

### 26. Which corrections require a reviewer to answer again?

Across [108 synthetic reviews](experiments/recheck/RESULTS.md), the checker matched a conventional calculation from job records. It kept 23 of 81 ordinary notes. Comparing only the endpoints missed two intervening changes. Keeping requested fields whenever both verdicts passed retained seven ineligible notes. The [offline demo](docs/recheck.md) separates changed evidence, recovered checks, missing confirmations and insufficient grants. These are decisions at the end of overlapping windows. Reviewer time remains unmeasured.

### 27. Can small models choose a follow-up without exposing the wrong information?

The [two-model study](experiments/routing/RESULTS.md) used 16 new synthetic runs, with 12 held out. On Qwen3 1.7B, supplying selected values saved 19.5% of prompt tokens and tied job records at 8 of 48 exact decisions. Both caused 39 unsafe keeps. Supplying the checked decision itself gave 10 exact decisions. The smaller model kept every held-out note. Most unrestricted first tokens from the larger model fell outside the seven-letter menu. Keep direct host control. Any later model study should first test the response format on separate development examples.

### 28. Can a release desk check a queue of notes at once?

The [batch reader](experiments/review_batch/RESULTS.md) matched both repeated calls and a calculation from job records on 64 synthetic notes. In 83 changes to one note's access or confirmation, all 249 neighboring decisions stayed the same. Checking 16 eligible notes against 256 observations took 53 ms together and 845 ms individually on one local Python installation. These are execution times. We have yet to measure human review effort.

### 29. Which follow-ups are new since the last review?

In a [comparison of four methods](experiments/review_updates/RESULTS.md), reading the interval caught all 70 updates and avoided 31 repeat flags across 126 simulated displays on existing histories. Comparing the instructions alone missed eight changes. On 72 additional scripted displays the interval matched all 35 updates, including changes after a recovery and changes to permissions. The checker assumes the host knows exactly which rows were shown.

### 30. Can two workers remember only what a reviewer saw?

Across [ten simulated schedules](experiments/review_desk/RESULTS.md), marking the full prepared queue hid 24 of 67 fresh flags. Accepting replies in arrival order missed one and wrote one display to the wrong reviewer. Confirming the displayed subset against the current publication and host metadata caught all 67. It repeated seven flags while confirmations were missing, pending or too late. The host still has to authenticate the reviewer and identify the rows shown.

### 31. Can an agent explain a fresh flag to another agent?

Across [396 synthetic reviews](experiments/review_cause/RESULTS.md), the last two observations missed 70 events and identified a later event in 140 more. The checked cause, full job replay and selected interval agreed on all 322 first events and 74 absences. Checked causes used 73,284 bytes against 79,604 for the selected interval, though the interval was smaller on 138 reviews. These figures exclude distributing local evidence. Five local verification calls over 256 observations had a median cost of 34.20 ms each.

### 32. Can a receiver check a queue of explanations efficiently?

The [mixed queue study](experiments/cause_queue/RESULTS.md) checked 256 notes against 12 observations. The shared reader verified the history once, compared with 192 times individually. Its median time was 5.87 ms against 307.95 ms in three local trials. Peak traced Python allocations fell from 526,155 to 405,508 bytes. The array cost 257 extra bytes. A direct calculation from trusted jobs took 0.258 ms and sent nothing. Use that path when no incoming message needs verification. Six inconsistent queues were rejected as a unit.

### 33. Can a coding assistant ask why its own review changed?

The [MCP study](experiments/review_tool/RESULTS.md) matched all 12 synthetic notes against the CLI and job records. Seven invalid or unavailable requests returned no review. The single-note interface limits what the client sees. Reading all 12 cost 3,597 bytes in responses alone, compared with 2,239 bytes for the private CLI array. The host still has to supply an ID and keep permission changes current.

### 34. Can an assistant report a correction without confusing it with today's verdict?

Across [48 held-out notes](experiments/retelling/RESULTS.md), neither local model produced an exact claim with either the timeline or the checked MCP result. All 12 status changes supplied to Qwen3 1.7B through MCP yielded the correct revision but the earlier status as the proposed event. The direct template matched all 48 reference claims. The cause of the model error remains untested.

### 35. Can named transition fields reduce direction errors?

With [matched reversals](experiments/direction/RESULTS.md), Qwen3 1.7B read both directions correctly on 3 of 18 held-out status pairs across both named key orders and 0 with arrays. Changing key order flipped correctness on 10 of 36 transitions. Even with the destination alone the model missed all six verified receipt expiries. Keep the wire stable and deliver values directly from the checked host.

### 36. Can agents pass a reference to a correction without copying the answer?

Across [19 scripted reports](experiments/review_refs/RESULTS.md), checked references released all five valid drafts and rejected all 14 invalid ones. Checked literals also prevented wrong answers but accepted a replacement queue with identical values. A fixed host template supplied all 14 available reports without sending drafts.

In the [paired model study](experiments/ref_copy/RESULTS.md), Qwen3 1.7B placed an alias correctly in both orders on 8 of 12 held-out requests and a full reference on none under exact byte comparison. All 24 full references were intact inside pretty-printed JSON. An exploratory replay allowing only JSON spacing gave 12 of 12 pairs with full references and 11 with aliases. Neither method worked across both orders on the smaller checkpoint.

### 37. Does checking a resumed draft help when the workflow restarts?

In the [process comparison](experiments/restart/RESULTS.md) both a versioned lookup and a saved reference draft released all five valid reports and rejected 14 invalid ones. The fixed template delivered all 14 available reports. A [LangGraph SQLite replay](integrations/langgraph/README.md) found that checking literal copies on resume still left 36 explicit answer occurrences in the completed histories of five unavailable reports. The reference application stored zero explicit answers. These counts describe the application state we selected.

A [forced exit around publication](tests/test_review_checkpoint.py) left a private staging name that survives a successful retry. Include the whole job directory in retention policies. Replaying archived model drafts preserved all 224 direct decisions. Process recovery cannot repair a wrong field choice or truncated response.

### 38. Can the host recover its own intent and prevent duplicate delivery?

A [local coordinator and an application outbox](experiments/delivery/RESULTS.md) each committed eight eligible arrivals once, recovered all five lost replies and withheld every stale read. The application recovered receipts slightly faster. Neither implementation retained explicit answer markers in the new rows. Both retained private routing data for every request.

In [three controlled interleavings](experiments/delivery/contention.md), the coordinator let a correction commit during a draft read and withheld the pending arrival. The application held its writer lock through the read and accepted before the change. [Worker tests](tests/test_review_delivery_workers.py) exercise competing processes and abrupt exits. The guarantee ends at a local row in the shared review database.

### 39. Can independent agents reconcile a review after their stores diverge?

In the [two-process comparison](experiments/exchange/RESULTS.md), JSON and Agent2Agent offers had the same outcomes. Each recovered all eight lost receipts without duplicate arrivals. When both desks had to agree, producer checks reduced stale returns from ten to one in 30 attempts. Three aligned reads were also withheld. The [SDK replay](integrations/a2a/README.md) verified a specific completed task through protobuf and ProtoJSON. Live agent discovery and network delivery remain untested.

One producer change occurred after it prepared a reply and before that reply reached the recipient. An authenticated withdrawal arriving first prevented the stale disclosure. A late withdrawal could only prevent later reads. The original exchange left tracking and retrying outstanding offers to the host.

### 40. Can a producer reliably withdraw every affected offer after a restart?

[Two passes after forced exits](experiments/withdrawals/RESULTS.md) reached 21 of 22 affected tasks with either a conventional outbox or PremiseWire. A separate retry recovered the last one when the connection returned. After known changes both reduced stale reports from seven to two with no unnecessary cancellations. A late notice and a broken link each left one answer exposed. All policies missed four stale answers after an unobserved correction.

The [local cost comparison](experiments/withdrawals/COST.md) favored indexed withdrawals when only four of 512 offers changed and the host polled frequently. A single SQL query was quicker to list a change affecting all 512. The product trades extra work during issuance and permission changes for cheaper empty polls.

### 41. Can an independent Node.js recipient still enforce a Python withdrawal?

In [12 schedules per recipient and encoding](experiments/recipients/RESULTS.md), each recipient returned six current reports, withheld 16 and returned two stale reports in 24 attempts. A withdrawal during a live check stopped the read. Late delivery and routing to another task each exposed one first read. All second reads after withdrawal were withheld. The results matched for JSON and A2A.

[Process exit tests](tests/test_review_receiver_workers.py) interrupted Node before and after committing an arrival or withdrawal. The next worker recovered committed records and could retry interrupted operations. The [recipient guide](docs/review-receiver.md) covers switching between Python and Node at one local desk. Network delivery, peer identity and timeouts remain host responsibilities.

### 42. When can a reviewer keep a checked answer after an update?

The [two-desk experiment](experiments/renewals/RESULTS.md) found that a final pass can hide a failure between observations. An unchanged verdict can also have a different proof. Both desks needed fresh permission to renew a historical claim. A simulated reader that relied on equal endpoints would reuse eight expired approvals, including two after access was withdrawn.

Across 11 updates, changed jobs reduced evidence and review traffic by 45.1% relative to sending each new capture. All three checked approaches returned eight replacements and held three. One bad cache forced an additional full transfer for each incremental approach. [Local timings](experiments/renewals/COST.md) show the cost of rechecking source history during packet creation.

### 43. Can a small model tell a recovered failure from an uninterrupted pass?

In the [frozen comparison](experiments/interval/RESULTS.md), neither local Qwen3 model answered both members of any of 24 pairs correctly in both choice orders. The 1.7B reader answered unknown on every continuity question with either verified events or plain English. The table saved 39.4% of input tokens over job rows and 4.7% over prose. The comparison found no advantage in reliable interpretation.

The [interval checker](docs/review-interval.md) agreed with independent job calculations on all 216 held-out answers and denied the six restricted histories without a prompt. An agent can now send a standalone program. A receiving agent checks the exact evidence and rules against its own trusted history before asking whether the build recovered.

### 44. When does verifying a handoff earn its cost?

In [186 handoffs per direction](experiments/policy_exchange/RESULTS.md), conventional application checks and both language readers rejected all 30 expired decisions. A direct lookup used less processing time and answered the current question without checking an earlier decision. An application digest and a [policy stamp](docs/interval-policy.md) both used 32 bytes per message. The shared rule allowed both services to adopt a new condition from one file. It changed 33 of 72 answers without edits to either reader.

### 45. Can repeated checks reuse work without extending access?

In the [paired replay](experiments/policy_queue/RESULTS.md) each reader verified 288 queues, withheld 24 after an authority change and rejected 24 stale or edited deliveries. For 32 questions under one policy the median Python queue took 0.786 ms against 34.865 ms for separate full checks. A trusted application took 0.029 ms. A final check still leaves a race before an external action.

[Open Policy Agent](integrations/opa/README.md), direct application logic and PremiseWire agreed on all 288 answers given the same verified facts. The cost of maintaining the history and exchange alongside an existing policy engine remains an open question.

### 46. Can a team keep its existing policy engine?

In the [mixed-engine study](experiments/contracts/RESULTS.md) a conventional application using Rego at both ends and the Wire queue caught the same stale deliveries. Both needed an authority check at use. Node.js Wire and Python with OPA accepted 144 matching decisions and rejected 30 mismatches in each direction. A mismatched policy pair still agreed on 18 of 27 synthetic inputs. A [preflight](docs/review-contract.md) reports the first counterexample. Keeping both files up to date remains extra work.

### 47. Can a team maintain just one rule source?

For the [three-fact policy](experiments/tables/RESULTS.md), one Rego file produced a 429-byte table per revision. Python with OPA and Node.js with a table accepted 144 current receipts and rejected 72 stale receipts in each direction, including 39 with unchanged answers. A direct application check was fastest. The table recovered setup work in an estimated 53–54 reads compared with starting a new OPA process each time. The experiment covers a finite domain with trusted policies.

### 48. Which saved reviews really need a person's attention after a rule change?

The [paired comparison](experiments/rollout/RESULTS.md) reopened 321 notes, renewed 567 and withheld 48 in a synthetic workload. A direct application matched both verified readers at lower cost. Comparing policies on current evidence alone missed 177 of 243 necessary reviews when history advanced. A change index brought no material speed improvement. Recheck all selected answers by default and compare authority again at use.

### 49. Can a saved review survive repeated changes and a process restart?

The [durable review comparison](experiments/ledger/RESULTS.md) caught all 792 required reviews across 72 synthetic histories. Comparing endpoints missed 120. Four interrupted writes and replies recovered without duplicate application. A trusted SQLite application matched the queue summaries at about a quarter of the processing time. Prefer it for a single service with trusted ordered inputs.

### 50. What happens when a reviewer goes offline and misses several decisions?

The [offline study](experiments/catchup/RESULTS.md) recovered all 486 required reviews. Comparing just the first and last answers missed 120. The verified batch took 165 ms across 144 recoveries against 501 ms for separate verified writes. Full trusted replay in memory matched the decisions in 3.64 ms. Caching eliminated the transfer benefit for repeated evidence. Four process exits preserved either the original or the complete new queue.

### 51. Can the language report a reversal for any saved question?

On [453 saved openings](experiments/changes/RESULTS.md), the answers to 47 return questions depended on the order. Comparing endpoints missed 45 of 998 verdict changes. Ordered queries agreed with every replay. The [archived model readings](experiments/changes/READINGS.md) gave three examples of early support despite a correct ending in one 60-case run.

### 52. Which changes could a recipient actually see?

The [visibility study](experiments/visibility/RESULTS.md) matched direct logs in 6,594 trials. Replaying messages individually gave different findings in 2,496. The recorder preserved grouping across 325 lost replies. Missing boundaries left some questions unresolved. A direct log remained faster for trusted local decisions.

### 53. Can a second reviewer check a receiver's history incrementally?

The [journal study](experiments/journal/RESULTS.md) verified 737 updates. Sending just new events saved 38.1% against full retransmission. Reusing the exact closing cache saved 75.5%. Fetching new events separately to use the cache cost more than the direct update every time. All 120 retries preserved the recorded history. A trusted local application still answered faster.

### 54. How much work must a reviewer repeat after a single correction?

The [watch study](experiments/watch/RESULTS.md) matched 15,263 question results in each of two encodings. On a 16-target release, withdrawing one test needed two rule checks, removing shared approval needed all 32 and replacing evidence without changing the answer needed none. A dedicated application with trusted input was faster. Full visibility replay also won on 128 consecutive changes to a deep rule chain.

### 55. When should we evaluate a whole batch together?

In the [frozen comparison](experiments/watch_batch/RESULTS.md), automatic selection chose batch for 12 of 18 new schedules. Summed Python medians were 21.832 ms for incremental, 13.143 ms for batch and 13.630 ms for automatic. Always using batch also gave the lowest aggregate time on [both Node.js versions](experiments/watch_batch/PEERS.md). Individual results varied. A single save favored incremental. Keep both methods available.

### 56. Can a running reviewer avoid reloading an entire SQLite journal?

The [session comparison](experiments/journal_session/RESULTS.md) checked separate, combined and incomplete updates. After 2,044 earlier saves, four inline updates and a retry took 19.576 ms with one session and 95.251 ms with ordinary calls, including session startup and shutdown. Reopening on each call offered no consistent advantage. A [session](docs/journal-session.md) checks the opening and reloads after another SQLite writer commits. It requires a stable file under SQLite's control.

### 57. Can a reviewer reuse checked events across cached updates?

The [cache study](experiments/journal_cache/RESULTS.md) paired 72 streams. With 2,044 prior saves, four new saves and a retry took 19.348 ms using a checked journal, 53.382 ms with a list and 19.374 ms with inline evidence. Building and updating the source for this transfer took the total to 36.584 ms. [Reuse](docs/journal-cache.md) helps when the source already exists.

### 58. Can partial local evidence help a reviewer?

The [partial evidence study](experiments/journal_partial/RESULTS.md) reproduced 162 exchanges with both readers. Requesting missing writers reduced first-delivery bytes in eight of twenty uncompressed cases. With half of 32 large records already available, bytes fell from 16,580 to 8,548 while median CPU rose from 357.5 to 619.5 microseconds. Gzip flipped this result on repeated records, with 364 bytes inline versus 490 for partial delivery. A [read-only comparison](docs/journal-partial.md) checks a team's own saved histories. Keep inline as the default and retain the existing wire formats.

### 59. Can checked writer prefixes reduce the cost of a partial handoff?

The [prefix study](experiments/journal_prefix/RESULTS.md) matched earlier readers on 162 deliveries and 1,890 refusals each. Reusing checked writer histories took less first-delivery CPU than rebuilding event lists in 288 of 288 Python trials. It beat inline delivery on median CPU in only four of 48 cases. At 2,016 prior events with varied evidence, gzip and a ready source, 0.553 ms of extra delay at 100 Mbit/s would erase the projected advantage. Keep inline as the default.

### 60. Can a desk choose before sending an inventory?

A [fixed receiver rule](experiments/journal_route/RESULTS.md) asked for missing evidence in 21 of 72 trials across four link profiles. Sixteen requests saved elapsed time against inline. All five losing requests involved shared attachments across writers. Median elapsed savings across histories were negative for every profile. A [counterexample](experiments/journal_route/ambiguity.py) shows why identical receiver inputs can have opposite compressed byte winners. Keep the rule experimental and send inline by default.

### 61. Can a second agent explain a temporary reversal in one checkable message?

The [release review](experiments/journal_brief/RESULTS.md) matched the trusted template on 24 scripted histories. Each reader rejected all 272 incorrect messages or pins. Comparing endpoints alone missed eight recoveries, four changes of approval and four gaps. The brief costs 17,288 bytes on top of the saved history. Both small models chose A for all 432 presentations each. Render the verified result directly.

### 62. Why did two reviewers disagree about the same correction?

The [paired review study](experiments/journal_comparison/RESULTS.md) matched an application replay on 32 scripts and 800 combinations of the same histories. Closing verdicts alone missed five disagreements and gave six definite answers across gaps. Treating any record difference as a verdict disagreement raised ten false alarms. The reports cited 128 of 289 event appearances. Both readers still replayed both complete histories. A model often dropped uncertainty even when supplied with the correct result.

### 63. Which gaps can actually change the comparison?

The [exhaustive study](experiments/journal_gaps/RESULTS.md) let both readers settle one of six uncertain verdicts from the earlier release examples. In a separate matrix of 42 histories per desk they settled 1,321 of 1,700 uncertain verdicts, including 211 matches. All 379 others could go either way. A custom Rego application matched both axes on all 1,796 prior and matrix pairs. Six additional controls exceeded the limit and four safe verdict matches stayed unresolved.

### 64. Can a release owner compare two saved build histories without writing integration code?

One local command reads the two histories and a trusted context. A [direct script](experiments/build_review/RESULTS.md) could settle three verdict comparisons beyond the general search limit. The new single-attempt calculation matched the script on all 273 pairs. A [separate five-job check](experiments/build_review/COUNTS.md) verified the counts on every pair of partial histories. The checked workflow still needs an independent source of authorized captures.

### 65. Which original save should the reviewer look for?

The [archive question study](experiments/build_explanation/RESULTS.md) checked 1,024 synthetic pairs. One question guaranteed an answer for 108 of the 299 ambiguous pairs. Prioritizing a job relation already known at the other worker helped in some cases. A simple rule with the same priority matched that coverage on distinct contexts. The current explanation cannot record an answer or confirm that a real archive has the information.

### 66. Can a reviewer narrow a disagreement with an archive record?

The [answer command](docs/build-answer.md) and both language readers check one local publication relation against the original question. A SQLite worker can supply a projection from its pinned journal. Of [897 complete synthetic answers](experiments/build_answer/RESULTS.md), 672 settled the comparison. Every incomplete record and unchanged repeat poll left the question open. A direct script tied the checked handoff. The host still has to provide current authority at the time of use.

### 67. What if the archive changes before a reviewer acts?

The [read-only refresh](docs/build-refresh.md) retains an accepted answer and checks the active worker journal between two permission checks. A correction can change the finding, a new grant can renew it and a withdrawal can leave the reviewer without a current answer. Python and Node.js agreed on [360 simulated display schedules](experiments/build_refresh/RESULTS.md). A two-check script matched the reader. Checking only at the start allowed 96 unsupported claims.

### 68. Can two services check the live archive without sharing a database?

The [local worker](docs/build-worker.md) gave the Node.js reader the same checked results as direct Python access in [ten synthetic cases](experiments/build_worker/RESULTS.md). The reader never received a database path. A guarded cache missed three corrections and showed two unsupported answers. The reader withheld its finding in all three additional channel fault tests. The two processes exchanged 2,209 bytes for the ten cases. The [paired median cost](experiments/build_worker/TIMING.md) for supported displays was 1.011 ms above direct access on one Mac. Both processes still depend on a trusted local account.

### 69. Which disagreements need a second question?

The [planner](docs/build-followup.md) found one comparison that settles every complete reply in 117 of the [225 synthetic cases](experiments/build_followup/RESULTS.md) left open after the first answer. The first available question did so in 91. The selected questions required 312 new positions in total, compared with 308 for the baseline and 1,064 for both full histories. In 108 cases any one question can still leave uncertainty. Python and Node.js agreed on 900 plans and answers and each rejected 2,700 changes under stale grants. Current permissions still come from the host.

### 70. Can a reviewer safely reopen a two-answer decision?

The [reader](docs/build-reopen.md) checks both permissions and records, stopping before the second lookup when the first answer changes. In [672 synthetic checks](experiments/build_reopen/RESULTS.md), both runtimes returned all 96 supported second replies and withheld all 576 unsupported ones. Checking just the second record showed 336 unsupported replies. Checking both permissions with the first row cached matched the full reader outside 144 isolated first-record faults. The full reader made 1,152 journal calls versus 408 with the first row cached. The two-job SQLite check took [2.83 ms at the median](experiments/build_reopen/TIMING.md) on one Mac. Trusted host decisions remain essential.

### 71. Can a small local model choose the right next step after a correction?

The [action study](experiments/build_actions/RESULTS.md) found 959 malformed replies in 960 free generations. With six possible next tokens, the best model and format pairing reached 47/240. Always choosing one fixed action other than read gives 48. Both host implementations selected all 240 expected actions and refused every stale menu. Use the host for fixed policy decisions. A model may still help with the less structured work of understanding a request.

### 72. Can a reviewer explain a blocked suggestion without exposing the archive?

The [refusal checker](docs/build-refusals.md) issues a small private packet. A second reader checks it against the original suggestion and current evidence before showing a locally defined message. On [390 synthetic refusals](experiments/build_refusals/RESULTS.md), the two readers matched direct local guidance. The cached template gave unsupported guidance 150 times, including 30 after withdrawal. Every stale or withheld review that needed a fresh check used the same packet and text. A receiver still needs trusted inputs and its own authority to display the guidance.

### 73. Which corrections need clarification before recording a claim?

On [60 synthetic conversations](experiments/correction_targets/RESULTS.md), exact commands found 10 of the 40 intended assertions with no wrong suggestions left after checking. Matching words and favoring recent claims found 33 but left 21 wrong suggestions. Qwen3 1.7B found 25 in chronological order and left 19 wrong suggestions. Moving the choices changed its answer on 49 histories. Python and Node.js agreed on all 376 eligibility checks. A valid reference can still point to the wrong claim.

### 74. Can one short question narrow the choice without hiding the right claim?

In [48 synthetic conversations](experiments/correction_choices/RESULTS.md), two suggestions exposed 29 of 36 intended claims. Expansion exposed all seven others. The simulated short path required 19 extra questions and displayed 20.4% fewer words, below the planned 25% reduction. Python and Node.js agreed on all 528 replies and each withheld 1,584 stale answers. The first suggestion would still have been wrong in 29 of 48 conversations.

### 75. Can a writer expand a list without losing their place?

On [32 new synthetic histories](experiments/correction_expansion/RESULTS.md), replacing a short menu moved 23 of 24 original rows. Appending moved none and avoided reinserting 226 words of labels. The two readers agreed on all 256 final replies and each rejected all 768 stale verifications. Sending a second menu used 14,478 bytes across the study. Append used 11,851, local chronological replacement 11,839 and full first 11,730. No user reading time was measured.

### 76. Can two workers handle a repeated answer exactly once?

The [delivery replay](experiments/correction_queue/RESULTS.md) produced one local review entry per conversation across 576 valid final deliveries for 192 conversations. Deduplicating by reply bytes lost 96 legitimate answers. A shared set of conversation IDs matched the final counts. The queue also recovered the original sequence after restart and rejected 1,152 stale submissions. A single local record cannot ensure a downstream action happens only once.

### 77. How much does routing a reply need to cost?

The [transport comparison](experiments/correction_frames/RESULTS.md) covered 216 synthetic conversations and 672 deliveries. PWS1 used 95,136 bytes including menus and retries, against 220,765 with complete JSON envelopes and 144,213 with the route supplied separately for JSON replies. Both readers agreed on 288 distinct messages. Each queue stored the same decisions and recognized every retry. Binary encoding increased processing time and left storage unchanged.

### 78. Can a busy local reviewer respond promptly during a burst of retries?

In [54 four-process trials](experiments/correction_contention/RESULTS.md), read first reduced the median p99 from 4.704 to 0.268 ms for committed retries, but increased it from 4.890 to 9.351 ms for a mix of retries and new work. The single writer reduced the mixed p99 to 2.300 ms and the median maximum from 170.774 to 3.636 ms. No alternative improved both measures for fresh work. Direct submission remains the default. All 62,208 deliveries matched the durable decisions.

### 79. Can one writer serve a live reviewer through a backlog and restart?

In [72 scheduled arrival trials](experiments/correction_backlog/RESULTS.md), the receiver met a 20 ms target for all paced offers on both CPU settings. Each 36-reply burst filled 16 slots and left 20 replies to retry. Direct submission completed more burst replies on time. Reopening and resending all 15,552 actions across the trials recovered every original sequence or recorded the first decision. The constrained Linux containers shared one Apple M5. Real target machines still need testing.

### 80. Can a sender clear a burst without overwhelming the reviewer again?

The [outbox](docs/correction-outbox.md) checks authorization before every offer and holds uncertain outcomes for review. In [96 trials](experiments/correction_outbox/RESULTS.md), all 20,736 scheduled actions received confirmations and retained their original sequences after replay. Fair scheduling added no retries with four callers and 16 slots. All three durable sender policies missed every 20 ms burst deadline. On one CPU, the median first admission in a burst already took 20.76 ms with fair scheduling.

### 81. Can the sender begin work sooner without risking unsaved replies?

A [group save](docs/correction-batch.md) commits up to 64 replies together. After losing the result, a host can compare saved packets before delivery. In the [one-CPU burst comparison](experiments/correction_batch/RESULTS.md), median trial p99 save time fell from 17.27 ms to 6.36 ms with all due inputs. All burst replies in that configuration reached storage within 20 ms. Only 156 of 1,728 received review confirmations by then.

### 82. Can an independent follow-up get a timely review without starving earlier work?

In [128 scheduled trials](experiments/correction_turns/RESULTS.md), all 27,648 decisions survived replay with their original sequences. With spaced waves on one CPU, two turns raised timely independent follow-ups from 0 to 107 of 192 while timely earlier decisions fell from 100 to 78 of 672. No linked follow-up met the target on that CPU. A bound on bypasses cannot guarantee a deadline. Keep the feature opt-in.

### 83. Can two assistants safely use a correction after review?

In [64 local replays](experiments/correction_edits/RESULTS.md), both readers verified every approved change after restart and matched a dictionary given the intended edits. Adding explicit operations to the conversation reduced Qwen3 1.7B's stale answers from 11 to 4 on the first layout. Unnecessary changes rose from 5 to 10. All three models missed the planned criterion. Keep the verified verdict in the host's control.

### 84. Can a second assistant show a current answer without asking a model to copy it?

In [320 scripted requests](experiments/correction_answers/RESULTS.md), the last-answer cache displayed 128 stale results including 56 wrong verdicts. A pin check prevented stale displays but led to 160 avoidable refusals. The reader that could fetch missing reports showed all 256 available answers and withheld 64. Median local recovery took 1.05–1.09 ms on one virtual CPU. The 95th percentile reached 34.17 ms.

### 85. Can a reader stay current as a real journal grows?

In [180 synthetic trials](experiments/replica_observer/RESULTS.md), the observer preserved full verification and cut median warm display from 80.19 to 15.39 ms at 2,048 events. Recovery fell from 167.87 to 83.33 ms. Peak process RSS rose by 452 KiB. When the host announcement lagged behind publication, only the reader relying on the announcement alone showed a stale answer.

### 86. Can a late correction be checked as cheaply as an early one?

Across [96 paired trials](experiments/prepared_correction/RESULTS.md), all prepared readers covered their setup cost within two warm displays. At 2,048 events the median prepared display was 0.162 ms for late corrections and 0.161 ms for early corrections. Late setup cost 30.318 ms. Restarting still requires preparation. The independent Node.js verifier agreed on all 320 replayed requests.

### 87. Can one dashboard refresh several answers from a single publication?

Across [72 matched pairs](experiments/correction_group/RESULTS.md), both methods used one fetch per missed delivery. For 32 approvals at 2,048 events the group cut median recovery from 408.77 to 53.04 ms and repeat reads from 365.55 to 11.59 ms. Node.js verified 84 answers in six groups. The strict group withheld 936 independently available answers across 72 single-row denials.

### 88. Which answers can a host safely keep visible when one permission changes?

The [panel study](experiments/correction_panel/RESULTS.md) found that an all-or-none dashboard showed 80 of 320 permitted answers in 24 scripted cases. Complete sections of four showed 208. Independent rows showed all 320 in the same bytes as individual verification. All 36 interruptions prevented display. At 32 approvals and 2,048 events, checking the 31 remaining answers took a median 15.419 ms against 18.747 ms with a shared journal and individual readers. Individual readers often won on short histories.

### 89. Can a small offline assistant answer a question about the right export?

In the [report selection study](experiments/report_questions/RESULTS.md), Qwen3 0.6B identified 50 of 64 available reports but picked an alternative in 44 of 64 withdrawals. Even exact matching substituted another report three times. The [confirmation menu](docs/report-menu.md) lets a person choose or decline. Python and Node.js agreed on 232 menus and refused 136 stale selections.

### 90. Can one short question distinguish similar reports?

The [clarification study](experiments/report_focus/RESULTS.md) kept all 96 intended names on the first screen. Across 224 requests the informed script displayed 19.7% fewer words. Inspecting the full alternatives before declining took 66 extra turns and 9.2% more words. Python and Node.js rejected all 200 stale replies and all 200 stale expansions. Keep the [short question](docs/report-focus.md) optional.

### 91. Can a desk reveal alternatives without making people read the same rows twice?

The [append study](experiments/report_append/RESULTS.md) kept 229 original rows in place that a replacement list would move. Both readers exposed all 16 targets outside the first view on request. In 256 decisions, checking alternatives before declining cost 5,231 displayed words with [stable positions](docs/report-append.md), 6,180 with replacement and 5,192 with the full list. Keep the full list as the default.

## Next engineering experiments

### 92. Can a desk tell when to show every name immediately?

Test whether a question mentions one report as context and asks for a different one. Compare starting with every name, always offering a shorter question when available and using a simple rule to keep the full list when the evidence is mixed. Freeze the rule before collecting results on new fictional desks. Count first-screen omissions, wrong choices, unnecessary declines, extra turns, displayed words and one-CPU time. Include queries where the requested name is withdrawn. Require explicit confirmation and keep all live checks.

### 93. Validate a paid pilot

Use [the existing alternatives](docs/alternatives.md) to frame the baseline. All 76 workflows resumed in the [LangGraph SQLite replay](integrations/langgraph/README.md). Checking the literal answers and checking references both prevented incorrect deliveries in this simulation. References also kept explicit answer values out of the paused draft.

Measure a single real workflow in read-only mode with permission. Establish baseline review time and correction errors before adapting the software. A buyer's willingness to fund continuation is a separate measure from model accuracy. Keep any deployment, purchases, distribution terms, outreach and data handling subject to explicit authorization.
