# PremiseWire

**An executable language for agents that need to change their minds.** Give each writer a set of claims it can make. Let agents exchange observations and corrections. A receiving agent can recreate the current decision, see what changed and check whether an earlier answer still holds.

Suppose a release assistant says a build is ready. QA then reports a failing device check. The earlier passing result stays in the record, the test status becomes disputed, and the release recommendation loses its support. If QA confirms it tested the wrong build, it can withdraw that report. The recommendation now has support again. A downstream consumer can verify all three states without asking a model to summarize the conversation.

![PremiseWire Studio showing conflicting test evidence at step four](docs/studio.png)

## Research on answer order

[Read the study and reproduce it offline](experiments/menu_order/README.md). In 60 new synthetic histories, rotating the answer choices changed which requests small models approved. The study separates letter and row effects, tests two rule checkers and reports the cases where pooling scores failed.

## Run it in a minute

Requires Python 3.11+. The core, Studio and the MCP server have no runtime dependencies. They work offline. On macOS, double-click **Start Studio.command** from the checkout or use the terminal.

```sh
PYTHONPATH=src python3 -m premisewire studio --open
```

In **Release review**, select events 3, 4 and 5. Inspect `tests.pass` to see which observations disagree. Select **Source** to edit a policy or paste another document. **Run** evaluates every event. **Export handoff** downloads a JSON packet for the current step. Close the terminal process with Ctrl+C.

For a reusable command and Python API, install into a virtual environment.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
premisewire example > review.pw
premisewire ask review.pw release.ready --step 4
python examples/relay.py
```

## Which claim should change?

QA asks to correct a revised Linux result. Both Linux and Windows have
active reports. Try the [offline conversation](docs/correction-target.md)
from the installed checkout.

```sh
python3 -m examples.correction_target_demo
python3 -m examples.correction_target_demo --proposal qa:2
python3 -m examples.correction_target_demo --clarify
```

The second proposal passes the permission check but picks Windows.
The third asks QA to clarify. Neither reader changes any record.
In [60 synthetic conversations](experiments/correction_targets/RESULTS.md),
none of three small models or two simple rules met both goals of finding
32 of 40 intended claims and leaving zero wrong suggestions after checks.

### Ask which report the writer meant

Two midnight map exports have different results. The [offline demo](docs/correction-choices.md)
offers two claims, lets QA see every active report, and rechecks the exact
choices before accepting an answer for review.

```sh
python3 -m examples.correction_choices_demo
python3 -m examples.correction_choices_demo --show-all --select qa:2
```

In [48 synthetic conversations](experiments/correction_choices/RESULTS.md),
the first two choices contained 29 of 36 intended claims. The full list
exposed the other seven. The shorter path showed 20.4% fewer words but
needed 19 extra questions. Try `--select qa:4 --scenario withdrawn` to see
why even an active claim can require a fresh question.

### Keep both suggestions in place

When both readers already have the journal, [Show all](docs/correction-expansion.md)
can append the remaining reports locally. Try selecting a newly visible
claim, or choose None to ask for clarification.

```sh
python3 -m examples.correction_expansion_demo --select qa:2
python3 -m examples.correction_expansion_demo --none
```

In [32 new synthetic conversations](experiments/correction_expansion/RESULTS.md),
replacing the list moved 23 of 24 existing rows across 12 expansions.
Appending moved none and used 18.1% fewer bytes than sending a second
list. Rebuilding the old list locally cost one byte less per expansion.
Showing the full list first required the fewest questions and bytes overall.

### Recover a lost confirmation

QA makes the same choice in two conversations. A worker saves the first
answer, then crashes before confirming it. The [local review queue](docs/correction-queue.md)
can recover the first entry on retry and still record the second answer.

```sh
python3 -m examples.correction_queue_demo
python3 -m examples.correction_queue_demo --none
```

In a [simulation with 192 conversations](experiments/correction_queue/RESULTS.md),
the queue recorded 192 entries from 576 valid deliveries. Tracking only
the inner reply bytes lost 96 legitimate answers. A shared set of conversation
IDs also got the count right. The queue checks permission again on retries
and never changes the underlying claims.

### Confirm a change and recover the result

QA checks a final log and finds that the East export passed. Preview the
[proposed correction](docs/correction-edit.md), then try approving it in
a temporary database. The second command drops the confirmation, reopens
the stores and verifies that retrying publishes nothing twice.

```sh
python3 -m examples.correction_edit_demo
python3 -m examples.correction_edit_demo --approve
```

In [64 synthetic cases](experiments/correction_edits/RESULTS.md), Python,
Node.js and a dictionary agreed on every result from the structured edits.
Even when given the verified answer, Qwen3 1.7B returned the wrong choice
in 10 cases on the first layout. The demo shows the checked result directly.

### Show what changed after approval

QA corrected a failed export to passed. Audit later reported a failure.
A second assistant missed that delivery. Try the [current answer
example](docs/correction-answer.md) to see the old result withheld, the
missing report recovered and the disagreement preserved.

```sh
python3 -m examples.correction_answer_demo
```

Across [320 synthetic display requests](experiments/correction_answers/RESULTS.md),
reusing the last answer produced 56 wrong verdicts. The reader that
checked live permission and fetched missing reports showed 256 correct
answers and withheld 64 when evidence or permission was unavailable.

### Keep a local dashboard current

Try a [Python observer](docs/replica-observer.md) that reuses a checked
journal and still checks live access. Audit publishes a conflicting
report while the dashboard is open.

```sh
python3 -m examples.replica_observer_demo
```

At 2,048 events, median warm display time fell from 80.19 to 15.39 ms
in a [synthetic one-CPU replay](experiments/replica_observer/RESULTS.md).
An early correction took 0.37 ms with the observer. A late one took
32.72 ms because there was more history to verify.

### Follow one correction across several requests

Keep one [verified edit](docs/prepared-correction.md) open while an
assistant checks for new reports. Every display still needs a live grant.

```sh
python3 -m examples.prepared_correction_demo
```

For late corrections at 2,048 events, the [paired study](experiments/prepared_correction/RESULTS.md)
measured a median setup cost of 30.318 ms and repeated displays of 0.162 ms
against 29.984 ms with fresh verification. A one-off read can cost
less with the original functions.

### Refresh a dashboard together

The [group reader](docs/correction-group.md) checks up to 32 approved
corrections against one publication. Python can recover a missed update
once for the whole panel. Node.js can verify the result independently.

```sh
python3 -m examples.correction_group_demo
```

For 32 answers at 2,048 events, median recovery fell from 408.77 ms to
53.04 ms in the [one-CPU study](experiments/correction_group/RESULTS.md).
If one permission is withdrawn, the reader withholds the whole group.

### Keep independently authorized sections visible

Use a [correction panel](docs/correction-panel.md) when a team can
review some exports independently. The host first chooses complete
sections. Both Python and Node.js reject changes to that decision
during verification.

```sh
python3 -m examples.correction_panel_demo
```

Across [24 synthetic cases](experiments/correction_panel/RESULTS.md),
a dashboard requiring every row showed 80 of 320 permitted answers.
Sections of four showed 208. Independently meaningful rows could show all
320. Keep related answers together whenever a partial view could mislead.

### Confirm which report to open

A print shop has both **Print Queue** and **Print Queue Delays**.
Try the [offline menu](docs/report-menu.md) to see how the desk checks a
selection before returning a status. Add `--interactive` to choose for
yourself or `--scenario revoked` to remove access while the menu is open.

```sh
export PYTHONPATH=src
python3 -m examples.report_menu_demo
```

In [64 synthetic withdrawals](experiments/report_questions/RESULTS.md),
Qwen3 0.6B picked another report 44 times. Exact phrase matching did so
three times. Keep a separate confirmation step even for a familiar name.

### Ask one shorter question

Three reports start with **Morning Route** and end with **Stops**.
The [parcel desk](docs/report-focus.md) offers North, South and West,
then checks the exact name a person confirms. Try `--interactive` and
choose `a` to see all reports or `0` to decline.

```sh
export PYTHONPATH=src
python3 -m examples.report_focus_demo
```

The [comparison](experiments/report_focus/RESULTS.md) kept every intended
report reachable. Across 224 scripted requests, checking every partial
list before declining took 66 extra turns and 9.2% more words than the
full menu. The short question is optional.

### Show more reports without moving a choice

In the [ferry demo](docs/report-append.md), West stays at number 2 when
the traveler opens three more reports. The Python and Node.js readers
check the exact position, full name and current access before answering.
Add `--interactive` to choose for yourself.

```sh
export PYTHONPATH=src
python3 -m examples.report_append_demo
```

The [comparison](experiments/report_append/RESULTS.md) includes 16 requests
whose intended report only appears after expansion. The full list remains
the default and a person confirms the choice.

### Limit unfinished reviews

Use the [local receiver](docs/correction-receiver.md) when several callers
share a writer. It checks the current grant and journal when a reply reaches
the front of the queue. A full receiver returns a busy signal. Keep the
original action until the reviewer confirms it.

```sh
python3 -m examples.correction_receiver_demo
```

In a [constrained Linux comparison](experiments/correction_backlog/RESULTS.md)
with one logical CPU, all 1,296 paced offers met a 20 ms target. During bursts,
720 of 1,296 offers needed a retry. Direct submission handled more burst
replies on time. The receiver is optional.

### Retry only when the reviewer is busy

Keep replies in the [local outbox](docs/correction-outbox.md) until the
reviewer confirms them. The sender checks permission on each attempt.
Try losing a receipt after the reviewer saves Birch's answer. On restart,
the host recovers the original entry without recording Birch's choice twice.

```sh
python3 -m examples.correction_outbox_demo
```

In [96 synthetic trials](experiments/correction_outbox/RESULTS.md), every
scheduled reply eventually received confirmation. Fair scheduling avoided
extra offers during bursts. All three outbox policies missed the 20 ms target
for every burst reply. The immediate policy met it for all 1,728 paced replies.

### Save a group before delivery

The [group save](docs/correction-batch.md) accepts every reply in one local
transaction or leaves the group unsaved. If the return value goes missing,
the host can check the original packets before it starts sending. Each
reply still needs its own permission check and receipt.

```sh
python3 -m examples.correction_batch_demo
```

In [one-CPU burst trials](experiments/correction_batch/RESULTS.md), saving
all due replies together reduced median trial p99 save time from 17.27 ms
to 6.36 ms. The reviewer confirmed 156 of 1,728 replies within 20 ms.
The rest arrived late.

### Keep linked reviews in order

Use the [ordered sender](docs/correction-turns.md) when a follow-up can
safely pass work for a different conversation. The host declares the
dependencies. The sender preserves order within each group and conversation,
including across callers. The original outbox behavior stays unchanged.

```sh
python3 -m examples.correction_turns_demo
```

In [one-CPU trials](experiments/correction_turns/RESULTS.md) with spaced
bursts, allowing two turns ahead of each ordinary head raised timely
follow-ups from 0 to 107 of 192. Timely earlier confirmations fell from
100 to 78 of 672. The ordered sender defaults to zero bypasses.

### Recover lost confirmations

When most replies were already recorded, [check for a committed retry](docs/correction-retry.md)
before taking a writer lock. The reviewer still checks the live grant and original choice.
If the first delivery went missing, the retry can record it.

```sh
python3 -m examples.correction_retry_demo
python3 -m examples.correction_retry_demo --scenario missing
```

In the [four-process comparison](experiments/correction_contention/RESULTS.md),
checking first helped when every reply was a retry. With new work mixed in,
a single writer gave shorter waits at the 99th percentile. Direct submission
remains the default.

### Send a smaller correction reply

When both peers support binary messages, the optional [PWS1 format](docs/correction-frame.md)
carries the route and reply in 40–137 bytes. The reviewer restores the exact
JSON and runs the same checks. Try the lost confirmation example.

```sh
python3 -m examples.correction_frame_demo
python3 -m examples.correction_frame_demo --none
```

In [216 synthetic conversations](experiments/correction_frames/RESULTS.md)
including opening menus and retries, PWS1 used 56.9% fewer bytes than full
JSON envelopes and 34.0% fewer than JSON replies with routing supplied by
the channel. Encoding took more CPU time. Queue storage stayed the same.

## Check a suggested next step

Both reviewers saw the same build pass. One corrected the save order.
From the installed checkout, try the [read-only example](docs/build-actions.md).

```sh
python3 -m examples.build_actions_demo --scenario corrected
python3 -m examples.build_actions_demo --scenario corrected --proposal B
```

The host recommends replacing the obsolete comparison. B passes the
same check. Try A to see the host reject a suggestion to keep the old
answer, or F to see it block another archive read. No model is required.
Python and Node.js agreed on [240 rotated menus](experiments/build_actions/RESULTS.md).
Two small local models struggled with both the answer format and the
choice itself. Use the host rules when the policy is known.

### Explain a blocked suggestion

A reviewer clicks **Keep** after an archive correction. With a current
menu, the host can explain why the replacement is needed. If the menu
was already open when the correction arrived, the reviewer needs a fresh
check. Try both cases from the installed checkout.

```sh
python3 -m examples.build_refusals_demo
python3 -m examples.build_refusals_demo --stale
```

The [receiver](docs/build-refusals.md) rechecks the explanation before
showing it. In a [synthetic replay](experiments/build_refusals/RESULTS.md),
the checked message and a local script using fresh evidence each gave
the expected guidance for all 390 refusals. Reusing the displayed menu
gave unsupported advice 150 times.

## Check a saved review after a correction

QA and release agreed on the order of two saves. Later, one desk
corrects its record. Can a reviewer still use the earlier comparison?
Run both scenarios from the installed checkout.

```sh
workdir=$(mktemp -d)
python3 -m examples.build_reopen_demo "$workdir/second" --scenario corrected
python3 -m examples.build_reopen_demo "$workdir/first" --scenario first
```

A correction to the second answer can change the result. A correction
to the first invalidates the plan, so the reviewer stops before asking
the second desk. See the [two-answer guide](docs/build-reopen.md) for
the CLI, Python and Node.js interfaces.

In [672 scripted checks](experiments/build_reopen/RESULTS.md), the
reader returned all 96 supported second replies and withheld the other
576. Checking both permissions but trusting a cached first record matched
those display decisions outside the 144 isolated first-record faults.
[Warm local timings](experiments/build_reopen/TIMING.md) include the
cost of checking the first journal again.

## Decide which question to ask next

QA saved Build before Unit. Release saw both checks pass between polls.
Did release save them in the same order? PremiseWire ranks the remaining
questions, shows what each answer would establish and requires separate
permission to check a second archive record.

From the installed checkout, try two versions of the same review.

```sh
workdir=$(mktemp -d)
python3 -m examples.build_followup_demo "$workdir/together" --scenario together
python3 -m examples.build_followup_demo "$workdir/gap" --scenario gap
```

The first journal proves a difference. The second preserves uncertainty.
In [225 synthetic cases](experiments/build_followup/RESULTS.md), the
selected question settled the comparison for every complete reply in
117 cases. Taking the first available question did so in 91. Follow the
[guide](docs/build-followup.md) to verify the same packets in Python,
the CLI and Node.js.

## Ask a separate worker about a correction

A release worker corrects two separate saves to one joint save. The build
still passed, but the earlier agreement with QA no longer holds. See how
a Node.js reader checks the correction, rejects the old reply and withholds
a finding when the Python worker goes offline.

From the checkout with the package installed, use macOS or Linux and
Node.js 22 or later.

```sh
python3 -m examples.build_worker_demo
```

The [worker guide](docs/build-worker.md) covers the local socket and both
permission checks. Only the Python worker receives a database path.
In [ten synthetic reviews](experiments/build_worker/RESULTS.md), both
live methods agreed. A saved copy missed three revisions and showed two
unsupported answers. Both processes run under one trusted account.

## Reopen a saved review

A release worker said it saved Unit before Build. Its corrected archive
shows both jobs were saved together. [Refresh the review](docs/build-refresh.md)
to check the latest permission and the active SQLite journal without
overwriting the earlier answer.

```sh
d=$(mktemp -d)/review
python3 -m examples.build_refresh_demo "$d" --scenario corrected
refresh_archive() {
  premisewire refresh-build \
    --left "$d/start.json" "$d/unit.json" "$d/final.json" \
    --right "$d/start.json" "$d/final.json" --expect "$d/context.json" \
    --explanation "$d/explanation.json" --previous "$d/previous.json" \
    --bookmark "$d/bookmark.json" --authority "$d/authority.json" \
    --journal "$d/active.sqlite" "$@"
}
refresh_archive --text
```

Use `refresh_archive --html > "$d/review.html"` for a printable page.
The local example simulates a trusted host. A real reviewer needs an
independent current authority. The check withholds the answer when
permission changes during the read.

## Did the two agents see the same evidence?

QA saw Unit pass before Build. Another worker reported both passing at
once. [Check the worker's own save record](docs/build-answer.md) to
distinguish a joint publication from two saves between polls.

```sh
d=$(mktemp -d)/review
python3 -m examples.build_answer_demo "$d"
premisewire answer-build --left "$d/start.json" "$d/unit.json" "$d/final.json" \
  --right "$d/start.json" "$d/final.json" --expect "$d/context.json" \
  --explanation "$d/explanation.json" --grant "$d/grant.json" \
  --record "$d/record.json" --text
```

Here the archive proves a difference. The original report stays available.
If the archive lacks a trustworthy position, the comparison stays uncertain.
The example creates a synthetic worker and its permissions. Real callers
must obtain the context and permission independently of any incoming answer.

## Find the original save that could resolve a disagreement

Two agents agree the build passed. Did both see Unit pass before Build?
[Ask which archive record to check](docs/build-explanation.md). The report
points to a pair of jobs and one interval at one worker. See how each
possible answer would affect the comparison, even when the archive cannot
settle it. Python, Node.js and the [optional A2A adapter](integrations/a2a/EXPLANATION.md)
can check the same explanation.

```sh
d=$(mktemp -d)
python3 -m examples.build_review_demo "$d"
premisewire pin-build --left "$d/start.json" "$d/unit.json" "$d/final.json" --left-commits \
  --right "$d/start.json" "$d/final.json" > "$d/context.json"
premisewire explain-build --left "$d/start.json" "$d/unit.json" "$d/final.json" \
  --right "$d/start.json" "$d/final.json" --expect "$d/context.json" --text
```

The example simulates a trusted collector. In practice, protect the
context separately and verify the packet against your own records.

## Compare two reviewers' GitHub checks

QA recorded Unit passing before Build. The release desk kept only its opening and closing polls. Both ended with the same passing checks. Did the release desk ever see Unit alone?

[Try the read-only build review](docs/build-review.md) with saved captures. One command compares both histories using a trusted context. A second service can verify the result independently. No custom policy, database or GitHub connection is needed for replay.

```sh
d=$(mktemp -d)
python3 -m examples.build_review_demo "$d"
premisewire pin-build --left "$d/start.json" "$d/unit.json" "$d/final.json" --left-commits \
  --right "$d/start.json" "$d/final.json" > "$d/context.json"
premisewire review-build --left "$d/start.json" "$d/unit.json" "$d/final.json" \
  --right "$d/start.json" "$d/final.json" --expect "$d/context.json" --text
```

One of the three possible evidence histories on the right matches QA. The verdict histories always agree. This example supplies both histories locally. In a real review, a trusted collector must provide the context separately and confirm which local publications were atomic.

## Can a missing save hide a lapse in test coverage?

QA lost the save boundaries between two records. The test runner recorded a new pass and withdrew the old one. If the new pass came first, QA always had a passing test. Reverse the order and there could have been a lapse. [Check the possible histories](docs/journal-gaps.md) in Python, Node.js or the read-only CLI.

```sh
python3 -m examples.journal_gaps_demo
```

## Why did QA see a failure that the release desk missed?

QA saved a failed rerun and its correction separately. The release desk published both together. They have the same final evidence and only one saw a failing verdict. [Compare both histories](docs/journal-comparison.md) to find where the difference first appeared.

```sh
python3 -m examples.journal_comparison_demo
```

This prints four checked examples. With Node.js installed, add `--json` to replay all 32 synthetic pairs through both implementations. An [optional A2A example](integrations/a2a/COMPARISON.md) checks the message inside a completed task.

## Did the build stay green?

Both agents see a pass. One missed a failure and its withdrawal. [Check a decision brief](docs/journal-brief.md) against the saved history in Python or Node.js. Try six checkout histories from this checkout after installation. Add `--json` with Node.js installed for all 24 cases and their cross-checks.

```sh
python3 -m examples.journal_brief_demo
```

## Should the gallery request just the missing records?

A studio has already verified sixteen plates. The gallery needs a correction before publishing the catalog. Compare the same handoff when a request can share a message and when it needs another round trip.

```sh
python3 -m examples.journal_route_demo
python3 -m examples.journal_route_demo --json > gallery.json
```

[Compare two saved journals offline](docs/journal-route.md). The [18-history experiment](experiments/journal_route/RESULTS.md) found that reusing local evidence can reduce bytes and still take longer. Keep inline delivery as the default.

## Can the customer still collect the books?

The counter scanner marked order 817 as collected. The clerk found a receipt for 871. Two corrections fit the same delivery instructions and lead to opposite decisions. Try the approved correction, a competing withdrawal and a retry after the reply goes missing.

```sh
python3 -m examples.journal_prefix_demo
python3 -m examples.journal_prefix_demo --json > pickup.json
```

[Python, SQLite and Node.js](docs/journal-prefix.md) can reuse a second journal and request only missing writer records. A checked copy helps with large, varied evidence. The [48-case study](experiments/journal_prefix/RESULTS.md) shows when building that copy or sending another request costs more.

## Is a smaller handoff worth a request?

The build service already has a test failure and its correction. The reviewer still needs the scan. Try the same delivery with short notes, long logs and a conflicting copy of the test results.

```sh
python3 -m examples.journal_partial_demo > checkout.html
python3 -m examples.journal_partial_demo --json > checkout.json
```

Open `checkout.html` offline. [Compare two saved journals](docs/journal-partial.md) · [Read the transfer measurements](experiments/journal_partial/RESULTS.md). The prototype runs from this checkout and uses the existing formats.

## Check what the front desk saw

The audio crew has the microphone reports. The front desk needs to know whether the show was put on hold between two saves. Reuse the audio crew’s checked evidence and compare three ways the front desk could have recorded the correction.

```sh
python3 -m examples.journal_cache_demo > soundcheck.html
python3 -m examples.journal_cache_demo --json > soundcheck.json
```

Open `soundcheck.html` offline. [Reuse a checked journal](docs/journal-cache.md) · [Compare the cost of building and reusing a cache](experiments/journal_cache/RESULTS.md)

## Recover a ticket after a lost reply

Two workers share a maintenance ticket. One saves a fault and loses its reply. The other retries the alert and receives a correction. A restart recovers the temporary hold even though the opening and closing receipts match.

```sh
python3 -m examples.journal_session_demo
python3 -m examples.journal_session_demo --json
```

A running reviewer can now keep a checked journal in memory between separate SQLite transactions. [Use a session](docs/journal-session.md) · [Compare startup and delivery costs](experiments/journal_session/RESULTS.md)

## Review a night of corrections

A shared channel closes and reopens before the morning ferry shift. Did every route have to wait? Open `ferries.html`, change which berth was affected and inspect what the reviewer could establish from each save. The reader can process a whole batch while preserving separate decisions.

```sh
python3 -m examples.watch_batch_demo > ferries.html
```

[Choose an evaluation method](docs/watch-batch.md) · [Read the comparison](experiments/watch_batch/RESULTS.md) · [Reproduce the results in Node.js](experiments/watch_batch/PEERS.md)

## Follow several decisions after a correction

A warehouse withdraws a reservation and then restores it. Packing and dispatch depend on stock. Emailing a receipt only requires payment. Open `watch.html` and switch between two saves, one combined save and a gap to see which answers changed and which receipts need new evidence.

```sh
python3 -m examples.watch_demo > watch.html
```

[Track questions in Python or the CLI](docs/watch.md) · [Read updates in Node.js](integrations/node/watch.md) · [Compare incremental and full evaluation](experiments/watch/RESULTS.md)

## Send just the updates since a review

The release agent saved a lab failure, then a correction. A second reviewer has the earlier approval. Open `journal.html` and try sending the two new reports, using an existing cache, or substituting the staging agent's record. All three histories end at the same snapshot. A separate pin identifies the release agent's actual sequence of saves.

```sh
python3 -m examples.journal_demo > journal.html
```

[Resume a review in SQLite](docs/journal.md) · [Exchange updates with Node.js](integrations/node/journal.md) · [Measure savings and cache costs](experiments/journal/RESULTS.md)

## Did the correction arrive with the mistake?

The venue announces a closure and withdraws it. Open `visibility.html` and change how the receiver saved the two messages. The booking ends up ready every time. Only separate commits make a conflict available to read. Lose the record of how they were grouped and the answer becomes unknown.

```sh
python3 -m examples.visibility_demo > visibility.html
```

[Record receiver commits](docs/visibility.md) · [Check a report in Node.js](integrations/node/visibility.md) · [Compare with application logs](experiments/visibility/RESULTS.md)

## Did both agents see a conflict?

The host confirms a meeting. The venue mistakenly announces a closure, then retracts it. One agent received the confirmation late. Both end up ready, but only one saw a conflict. Open `meeting.html` to step through the two inboxes and explore the 20 possible message orders.

```sh
python3 -m examples.changes_demo > meeting.html
```

The [changes command](docs/changes.md) follows any declared question between two snapshots. Give it a recorded order to distinguish verdict changes from evidence updates. Without a log it reports which changes are certain or possible when each writer’s own sequence is preserved.

[Verify in Node.js](integrations/node/changes.md) · [Compare full replay](experiments/changes/RESULTS.md) · [Inspect premature approvals in two models](experiments/changes/READINGS.md)

## Trace one correction across several agents

A build result is withdrawn. QA has an independent device pass, so its answer still holds. Packaging needs the build and changes its answer. A coordinator sees both reports. There is only one underlying correction.

```sh
premisewire trace examples/network/before.pwn examples/network/after.pwn --format html > trace.html
premisewire why-network examples/network/before.pwn examples/network/after.pwn coordinator
```

Open `trace.html`. Three verdicts changed, QA needs a fresh receipt and two independent decisions remain current. The explanation identifies the single original input `build:checks.pass`. A `use build as built` declaration passes the upstream decision into a local rule and records exactly which evidence it relied on.

[Write a network and verify a handoff](docs/network.md) · [Inspect a trace over MCP](docs/mcp.md#trace-a-correction-across-agents) · [See the controlled comparison](docs/network-results.md)

## Check what another agent proposes

Even when QA is still confident, its original evidence may be stale. Ask the receiver to check a proposed step against both histories.

```sh
before=examples/network/before.pwn
after=examples/network/after.pwn
premisewire trace "$before" "$after" |
  premisewire followup - qa --before "$before" --after "$after" --proposed keep
```

This prints `"action":"refresh"` and `"matches":false`, then exits 1. Omitting the proposal returns the checked step directly. [Follow-up checks](docs/followup.md) can recommend keeping, refreshing, withdrawing, pausing or requesting evidence. They never execute the proposed action.

[Python, Node.js and MCP examples](docs/followup.md) · [See how two local models handled corrections](experiments/receiver/RESULTS.md)

## Catch a reply that arrives too late

Build 29 fails. A reviewer recommends updating QA's citation. Build 30 passes before that response arrives. QA has independent support and still needs to update its citation. The proposed step is right, but the old reply points to a superseded result.

```sh
PYTHONPATH=src python3 examples/late_replies.py > late-replies.html
```

Open `late-replies.html` to replay the two messages arriving out of order. Then try an unrelated note and a missing writer. A receiver can check the exact request, decision and active evidence using [Python, the CLI or Node.js](docs/reply.md). A [local MCP tool](docs/mcp.md#return-a-reply-for-later-delivery) can produce the reply.

In [450 synthetic delayed replies](docs/late-results.md), comparing the suggested step alone missed 93 stale citations. Rechecking every changed snapshot flagged 185 current replies. PremiseWire and a conventional dependency queue both identified all 240 stale replies without unnecessary rechecks.

## Can a reply count twice?

Two workers pick up the same QA response. One crashes after saving the result. Another retries just as a new build arrives. The [local inbox](docs/inbox.md) checks the evidence and records a completion in one SQLite transaction. A retry shows the saved decision and how it holds up now. Registering a replacement can also close the original request atomically.

```sh
PYTHONPATH=src python3 -m examples.inbox_demo > inbox.html
```

Open `inbox.html` to move the build update or restart between workers. The [experiment](docs/inbox-results.md) compares full replay with the inbox and checks the actual writes during 1,000 simultaneous trials. The guarantee covers the local record in one database. External actions remain the host's responsibility.

## Did the other service record it?

The release desk saves a withdrawal, but the connection drops before the sender sees the acknowledgement. Then a new build passes. Repeating the withdrawal would cite obsolete evidence. With a [durable outbox](docs/handoff.md), the sender can recover the receipt for the earlier decision without resending it. Both services can check their own evidence before recording anything.

```sh
PYTHONPATH=src python3 -m examples.handoff_demo > handoff.html
```

In `handoff.html`, move the correction into the delivery window and delay when the desk learns of it. A recipient can still accept an outdated message when the correction is invisible to it. The [six-way comparison](docs/handoff-results.md) shows where a conventional queue matches PremiseWire and why each side needs a current checkpoint.

## Should the desk wait for a correction?

A build has passed since QA reviewed a failure. The desk still sees the failed build. An [independent checkpoint](docs/checkpoint.md) lets the desk wait for the missing events, check its evidence again and reject the old citation. An ordered route remembers newer answers even across restarts and replacement requests.

```sh
PYTHONPATH=src python3 -m examples.checkpoint_demo > checkpoint.html
```

In `checkpoint.html`, try the delayed build, then an unrelated guide edit. In [21 simulated schedules](docs/checkpoint-results.md), checking writers permitted to affect the decision held two valid first attempts, compared with ten for a whole snapshot. The fixed application matched the writer check with smaller messages. Every method missed a correction made after the last authority read.

## Is a second check enough?

A build passes between the last check and the write. If the service publishing the build can also record the decision, [check and accept in one transaction](docs/acceptance.md). A desk receiving the result later can verify what was accepted at that revision, even after a correction. It saves a historical record. A new release still needs its own decision.

```sh
PYTHONPATH=src python3 -m examples.acceptance_demo > acceptance.html
```

Open `acceptance.html` and move the update from **Between check and write** to **After the write**. Then lose the archive confirmation. In [25 simulated schedules](docs/acceptance-results.md), two independent reads let through three invalid writes. PremiseWire and a fixed SQL transaction each recorded all 19 eligible decisions with no invalid writes. The SQL control recovered faster.

## Can I still cite that review?

Yesterday QA approved a device using a lab result. Today a repaired build also passes. The verdict is unchanged, but the evidence behind it has changed. The [archive assessment](docs/temporal.md) separates what was true at acceptance from what a receiving agent can rely on now. It reports `rely`, `refresh`, `reject` or `wait` for the supplied current publication.

```sh
PYTHONPATH=src python3 -m experiments.temporal.explorer > temporal.html
```

Open `temporal.html` and select **45 · Wordgrid**. The row changed from RAIN to RING. The hint still works, but it needs a fresh citation. Switch between **Then** and **Now** and expand **Trace the evidence**. With the prose input, Qwen3 1.7B chose the old citation in all five menu orders.

In the [48-case study](experiments/temporal/RESULTS.md), prose gave that model more correct current answers than JSON (107 versus 86 of 240) and more obsolete reliance errors (35 versus 24 of 90). Even with both checked answers supplied, it repeated an obsolete answer 20 times. Keep the checked result in the application. Let a model explain the decision.

## What if an agent gives a different answer?

A release assistant repeats an approval based on yesterday's build. A receiving app can show the decision it independently verified, explain it and flag the fields that disagree. Try the [read-only decision brief](docs/brief.md) in Python, Node.js, the CLI or over MCP.

```sh
PYTHONPATH=src python3 -m examples.brief_demo > brief.html
```

Open `brief.html`. Keep **Reuse a saved answer** selected. Switch from **Build 30 passed** to **Build report restored**. The old decision agrees again, but it belongs to another revision. Then choose **Omit the citation**. The verified answer stays visible.

In a [replay of 1,440 frozen choices](docs/brief-results.md), accepting the model answer would show 717 wrong decisions and withhold 39. Requiring a perfect match would withhold 756. The brief, direct rendering and a conventional application guard each returned all 1,440 checked claims. These controls test structured fields. Free text remains unverified.

## Check what changed after a rerun

A workflow reports success after a rerun. Two failures cleared, but the required Package job is missing from this attempt. Should a second agent trust the earlier package check? Generate an offline report and open it in your browser.

```sh
premisewire compare-github examples/rerun/before.json examples/rerun/after.json --format html > change.html
```

Under a policy requiring fresh passes, the result is **unknown**. Four jobs have new or missing evidence. Three changes together explain the new verdict. [Capture your own checks and verify the handoff in Python or Node.js](docs/reruns.md) or use `premisewire transition earlier.pw later.pw GOAL` to explain changes in another policy.

In [1,152 synthetic pairs](docs/rerun-results.md), a simple reader keyed by job name and PremiseWire agreed on every verdict. In 492 pairs the verdict stayed the same while the evidence behind it went stale.

## Review a batch of saved decisions

[Run a release review offline](docs/pilot-replay.md) with up to 30 pairs of GitHub Actions captures. Freeze the sample first. Give a reviewer a worksheet with the job observations. Open the report separately to see where an agent should refresh its evidence, where the reviewer disagrees and which cases were excluded.

```sh
premisewire pilot demo | premisewire pilot freeze - > frozen.json
pin=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["digest"])' < frozen.json)
premisewire pilot sheet frozen.json --expect "$pin" --format html > worksheet.html
premisewire pilot report frozen.json --expect "$pin" --format html > report.html
```

This demo defaults to the 12 development cases. Keep the original digest separately. In the [full synthetic study](docs/pilot-results.md), both a job-by-job checker and PremiseWire caught all 14 outdated citations. Four of those decisions still had the same verdict.

## Compare decisions with and without assistance

Give two reviewers the same cases. One sees the CI jobs alone and the other also sees the checked suggestion. They switch roles across workflow runs. An independent reference lets you see which answers held up, how often the reviewers disagreed and where the sample is incomplete.

```sh
PYTHONPATH=src python3 -m experiments.trial --demo > paired.html
```

Open `paired.html` and filter the cases by disagreement. The [scripted example](docs/trial-results.md) deliberately introduces missing answers and corrections. The scripts leave 12 comparable pairs out of 18. [Prepare two offline sessions](docs/trial.md) to collect actual observations.

## Ask for the evidence behind one disputed answer

Two agents disagree about a rerun. To show that the tests failed, one failed job can suffice. To show an old receipt expired, the new attempt number can suffice on its own. A receiver can check a reply against its earlier capture and independent pins, without downloading the full rerun.

```sh
PYTHONPATH=src python3 -m examples.challenge_demo > challenge.html
```

Open `challenge.html` and change the claim or arrival time. The observer and planner need both captures. A newer capture or a missing freshness check withholds the answer. For small updates a conventional delta can use fewer bytes.

[Run a challenge](docs/challenge.md) · [Implement the wire format](docs/challenge-wire.md) · [Compare disclosure and bytes](docs/challenge-results.md)

## Recheck an answer that arrived late

An agent reports that a package is still queued. By delivery time the package has passed. The receiver can reuse the earlier contract test observation, check the new package result and learn exactly which part of the answer changed.

```sh
PYTHONPATH=src python3 -m examples.refresh_demo > refresh.html
```

Open `refresh.html` and try **Another clean run**. The tests still pass while the old receipt expires. Change the timing to see what happens when another update arrives during verification. Both Python and Node.js withhold the answer if either freshness check fails.

[Run a refresh](docs/refresh.md) · [Compare with a restart and two ordinary updates](docs/refresh-results.md)

## Let an agent ask for just the fields you chose

A passing verdict and permission to cite the previous receipt are separate questions. Choose `status`, `receipt`, `both` or `clarify`. Python and Node.js can check a proposed operation against an independently confirmed selection and the host's field permissions before opening either capture.

In our synthetic trial the larger local model selected the exact fields in 58 of 160 choices with a typed menu and 54 with prose. Fixed language rules got 27 of 40 questions right. Each model saw four option orders per question. Keep explicit selection for actual reads.

```sh
PYTHONPATH=src python3 -m experiments.scope.explorer > scope.html
```

Open `scope.html` and compare answers to the same request under different option orders. The page replays recorded decisions offline. It needs no model installation.

[Run a confirmed read](docs/scope.md) · [Inspect the locked design](experiments/scope/PLAN.md) · [Read the model comparison](experiments/scope/RESULTS.md)

## Decide what to ask before seeing the model's suggestion

```sh
PYTHONPATH=src python3 -m experiments.intent.review > intent.html
```

Open `intent.html` and choose which evidence you would request. The page then reveals the synthetic label and three readers' proposals. Check when an agreement would still send the wrong question to the host. The exercise runs offline with no model installation. Choices disappear when you reload the page.

On 48 fresh held-out questions, asking Qwen3 1.7B about each field separately reduced overbroad proposals from 26 to 14. Correct actions also fell from 22 to 10. The English rule selected 25 correct actions. Keep the caller's independent choice for real requests.

[Try three judgments in the CLI](docs/intent.md) · [Read the comparison](experiments/intent/RESULTS.md) · [Inspect the registered design](experiments/intent/PLAN.md)

## Follow a correction without reusing an old answer

A reviewer asks for the verdict and then switches to checking the earlier receipt. Give the reviewer one turn to keep, add or switch fields, or to leave the question open. The host checks their independent choice and current permission. It withholds the answer if the evidence changed while they were replying. Each live handle accepts one attempt.

```sh
PYTHONPATH=src python3 -m experiments.clarify.demo > clarify.html
```

Open `clarify.html` to compare two follow-up questions on the same 48 synthetic conversations. Change the caller's choice, permission or freshness and inspect the resulting fields. On these conversations Qwen3 1.7B interpreted 28 direct replies and 21 focused replies correctly. Prefer the explicit selection controls for actual reads.

[Handle a follow-up](docs/clarify.md) · [Read the experiment](experiments/clarify/RESULTS.md)

## Keep a correction across restarts

Run a Python worker and a Node.js worker against one temporary SQLite file. While the first worker checks a verdict, the reviewer changes the request. Node.js answers only the new question about the earlier receipt. The original worker withholds its result and a duplicate attempt never reaches the reader.

```sh
PYTHONPATH=src python3 -m examples.turns_demo
```

This offline example requires Node.js with `node:sqlite`, tested on 22.18 and 26.5. The `premisewire turns` commands also work with Python alone. A worker failure after claiming a turn requires explicit recovery. The host can replace the turn with a new question and a fresh confirmation.

[Try the operator commands](docs/turns.md) · [Compare four recovery policies](experiments/turns/RESULTS.md)

## What happens if a rerun finishes at the last moment?

Both builds passed, but only the newer receipt can be cited. A trusted observer publishes a new evidence revision after a worker's last source check. A tracked worker checks the revision again in the transaction that saves the answer.

```sh
PYTHONPATH=src python3 -m examples.tracked_demo
PYTHONPATH=src python3 -m experiments.tracked.explorer > tracked.html
```

Open `tracked.html` to compare five methods across 18 scripted updates. A transactional check stopped every answer that conflicted with a published change. Two stale answers remained where both the reader and the observer missed the change. Use a new tracked database for this workflow. The original single-use protocol and v1 stores remain supported.

[Publish a revision](docs/tracked.md) · [Review the results](experiments/tracked/RESULTS.md) · [Run the Node.js example](integrations/node/README.md#finish-a-revision-tracked-turn)

## Can a late pass hide a failed rerun?

A release assistant receives the same three messages in different orders. On delivery 3 an old pass arrives after the failed rerun. Open `observer.html` and step through the replay to see which verdict survives, which receipt still counts and when a reviewer has to answer again.

```sh
PYTHONPATH=src python3 -m examples.observer_demo > observer.html
```

A trusted collector records captures in source order. Python and Node.js can verify the same history. The local observer can skip a missing delivery when a later one carries the intervening evidence. Across 31 simulated schedules, arrival order reversed the publication 28 times. The observer and a conventional trusted position check both prevented every reversal. Both missed two reruns hidden from all readers.

[Set up the observer](docs/observer.md) · [Compare four delivery strategies](experiments/observer/RESULTS.md) · [Verify a feed in Node.js](integrations/node/README.md#verify-a-run-history)

## How much evidence needs to travel?

A release assistant has already verified the first five observations. It can acknowledge that history, receive just the sixth observation and reconstruct the same evidence as a reader of all six. A missing cache requires a complete copy. A conflicting history stops the update.

```sh
PYTHONPATH=src python3 -m experiments.feed_delta.explorer > transfer.html
```

Open `transfer.html` to vary the number of attempts, switch compression on or off and inspect recovery. Including replies, incremental transfers saved **91.8% of compressed bytes** on a 64-attempt synthetic history and **0.8%** across 31 short schedules. A numbered snapshot used fewer bytes but missed both conflicting histories. Use the complete feed to get started.

[Send an update](docs/feed-delta.md) · [Inspect the measurements](experiments/feed_delta/RESULTS.md) · [Use Node.js](integrations/node/README.md#send-and-restore-a-run-delta)

## Can we reuse a review after the jobs change?

The tests passed when a release assistant paused. They pass again when it resumes. Open `renewals.html` and choose **Try endpoints only** to see the failure that a comparison of those two passes misses.

```sh
PYTHONPATH=src python3 -m experiments.renewals
PYTHONPATH=src python3 -m examples.renewal_demo > renewals.html
```

A [run patch](docs/run-patch.md) sends changed job rows and keeps every recorded observation. In [11 local scenarios](experiments/renewals/RESULTS.md), both agents made the same decisions as a full replay. They issued eight replacement reports and withheld three. Including review messages, the patch used 21,722 bytes against 39,550 for new captures. Both took 23 evidence responses. These figures exclude request headers, prior acknowledgements and transport. [Compare preparation time and compression](experiments/renewals/COST.md).

## What happened while the reviewer was offline?

Open `catchup.html` and follow the rerun plan through a conflict that disappears. Try omitting a decision or withdrawing access. The receiver checks the entire sequence and commits the new queue once. It can resume after a lost reply without reopening an acknowledged note.

```sh
PYTHONPATH=src python3 -m examples.catchup_demo > catchup.html
```

[Recover an offline review](docs/catchup.md) · [Measure missed reviews, transfer sizes and recovery time](experiments/catchup/RESULTS.md)

## What if a decision changes back?

A build fails, recovers and ends up approved again. The reviewer has seen only the two approvals. Open `ledger.html` to follow four notes through five decisions and see why a conflict still needs attention. The local SQLite queue keeps changes pending across restarts until the reviewer acknowledges them.

```sh
PYTHONPATH=src python3 -m examples.ledger_demo > ledger.html
```

[Try the queue in the CLI](docs/review-ledger.md) · [Compare with replay and a small SQLite application](experiments/ledger/RESULTS.md)

## Which notes need another review?

The release rule changed while a review was waiting. One note asks if the build passes and if it needs another review. A second asks only about a rerun. Try the offline simulation to see which answers changed, which notes get fresh receipts and what happens when permission expires.

```sh
PYTHONPATH=src python3 -m examples.rollout_demo > rollout.html
```

[Verify one saved review in Python and Node.js](docs/rollout.md) · [Compare the four methods](experiments/rollout/RESULTS.md)

## Share one rule source across Python and Node.js

A reviewer cites a passing job. A rerun replaces it and passes again. Should the reviewer reopen the note? Try both policies in a standalone replay, then see which answers change across all 27 combinations of evidence. The replay uses local examples and needs only Python.

```sh
PYTHONPATH=src python3 -m examples.table_demo > table.html
```

[Build a decision table from Rego](docs/decision-table.md) · [Compare five ways to answer](experiments/tables/RESULTS.md)

## Keep a team's existing Rego rules

QA uses Open Policy Agent. The release assistant uses PremiseWire. Both agree that the build passed, but only one notices that a rerun replaced the cited jobs. Open `contract.html` to see why the mixed rollout rejects the receipt. The default replay uses a table for the Rego side and needs only Python.

```sh
PYTHONPATH=src python3 -m examples.contract_demo > contract.html
```

[Check a real Wire and Rego pair](docs/review-contract.md) · [Compare three implementations](experiments/contracts/RESULTS.md)

## Answer several questions under one approval

A release assistant checks a queue of questions about one build. The reviewer loses access just before the answers arrive. Open `queue.html` to see which checks already ran and why the recipient withholds all 16 answers. The example uses Python and Node.js locally.

```sh
PYTHONPATH=src python3 -m examples.policy_queue_demo > queue.html
```

[Run a queue and verify one 32-byte stamp](docs/policy-queue.md) · [Compare time and memory](experiments/policy_queue/RESULTS.md) · [Check the same four decisions in Rego](integrations/opa/README.md)

## Roll out a rule change across agents

A team decides that replacing a citation now requires review even if the build stayed green. Python and Node.js can apply the same [rule file](examples/policies/v2.pw), verify a decision against fresh evidence and reject a message prepared before the change. Open `policy.html` to compare the old and new decisions. This example requires Node.js as well as Python.

```sh
PYTHONPATH=src python3 -m examples.policy_demo > policy.html
```

[Try the command line and both readers](docs/interval-policy.md) · [Compare a local lookup, a forwarded question and checked answers](experiments/policy_exchange/RESULTS.md)

## Did the build stay green?

Two builds start and finish with identical passing jobs. Only one failed in between. Open `intervals.html` and try to spot the difference using only the first and last verdicts.

```sh
PYTHONPATH=src python3 -m examples.interval_demo > intervals.html
```

The [interval reader](docs/review-interval.md) checks the latest jobs, every recorded observation since a reviewer saw a pass, and whether the original evidence still matches. Python and Node.js can [exchange and check a program](docs/review-interval.md#send-an-executable-statement-to-another-agent) that answers `checks.recovered` and `report.unchanged`. [Compare two small models on the same histories](experiments/interval/RESULTS.md).

## Does a rerun require another review?

If a check passes twice, a note about the verdict may still hold even when the evidence behind it has changed. A failure between those passes matters too.

```sh
PYTHONPATH=src python3 -m examples.recheck_demo > recheck.html
```

Open `recheck.html` and switch **Note covers** from **Verdict** to **First receipt**. In 81 synthetic reviews, checking the selected fields throughout the history kept 23 notes and flagged 58 for follow-up. Comparing just the endpoints missed two changes. This is guidance for an existing note. Any new answer needs fresh authorization.

[Try the command line](docs/recheck.md) · [Compare six methods](experiments/recheck/RESULTS.md) · [Use Node.js](integrations/node/README.md#recheck-an-existing-note)

## Which notes need attention after a rerun?

```sh
PYTHONPATH=src python3 -m examples.review_batch_demo > review-desk.html
```

Open `review-desk.html` and compare **QA handoff** with **Archive entry**. Both were written at revision 2. The handoff cited a then-current receipt that just expired. The archive already called its receipt obsolete. Only the handoff needs another look. Switch to **Restored** to see why a passing build can still require review.

[Check a queue in Python or the CLI](docs/review-batch.md) · [Use Node.js](integrations/node/README.md#review-a-queue-of-notes) · [See timings and correctness checks](experiments/review_batch/RESULTS.md)

## What changed since I last looked?

```sh
PYTHONPATH=src python3 -m examples.review_updates_demo > updates.html
```

Open `updates.html`. The checks failed at R3 and R5. The instruction **Review verdict** looks identical, but the build passed at R4. The release brief has new activity. The audit record only tracks the original receipt, which stayed obsolete. Its review remains open. Choose **Mark as seen** to see the difference between seeing a request and resolving it.

[Integrate review updates](docs/review-updates.md) · [Use Node.js](integrations/node/README.md#what-changed-since-the-last-display) · [Compare four ways to flag updates](experiments/review_updates/RESULTS.md)

## Which notes reached the screen?

```sh
PYTHONPATH=src python3 -m examples.review_desk_demo > desk.html
```

Open `desk.html`. Mira sees the first row of a three-note queue. The other two should still look new to her. Dev has his own display history. Try **Retry** after a lost response, **Recovery** after a passing rerun and **Late tab** to see an old acknowledgement rejected. The simulation runs locally and sends no notifications.

[Use the shared review desk](docs/review-desk.md) · [Confirm from Node.js](integrations/node/README.md#confirm-displayed-rows) · [Compare three acknowledgement policies](experiments/review_desk/RESULTS.md)

## Can a second agent verify the first change?

```sh
PYTHONPATH=src python3 -m examples.review_cause_demo > cause.html
```

Open `cause.html`. Mira last saw a failure at R2. The last two builds failed as well. Agent A reports a brief recovery at R3. Select R3 as the last display and the explanation moves to the next failure at R4. Give Agent B a different display record or withdraw access to see it reject the original message.

The checked explanations matched a job calculation on 396 synthetic reviews, including 74 with no fresh event. Sending all selected observations since the last display preserved the same information about the first change. The checked packets used 7.9% fewer bytes overall. Both agents need trusted local evidence to verify them.

[Send and verify a cause](docs/review-cause.md) · [Use Node.js](integrations/node/README.md#verify-the-cause-of-a-review-flag) · [Compare four messages](experiments/review_cause/RESULTS.md)

## Can a receiver check the whole queue in one pass?

```sh
PYTHONPATH=src python3 -m examples.cause_queue_demo > queue.html
```

In `queue.html`, select Jo's row and choose **Duplicate**. Mira and Jo saw the same failure and both need the same update. Copying Mira's packet into Jo's slot still rejects the entire delivery. Choose **Rebuild and verify** to recover. The host verifies the history once and keeps each reviewer's display and permission separate.

On 256 simulated reviews over 12 observations, 192 required evidence. The shared verifier took 5.87 ms against 307.95 ms for separate calls in one local comparison. The ordered JSON array added 257 bytes. Each element remains a standard v1 packet. Keep queues private to the trusted host and send each reviewer only their permitted result.

[Verify a queue](docs/cause-queue.md) · [Node.js example](integrations/node/README.md#verify-a-queue-of-review-causes) · [Study design and measurements](experiments/cause_queue/RESULTS.md)

## Ask why your review changed

```sh
PYTHONPATH=src python3 examples/review_tool_demo.py > review-tool.html
```

Open `review-tool.html` and compare **Brief** for Mira and Jo. Mira already saw the failure, so her next change is the recovery. Jo still needs to see the original failure. Choose **Revoke access to Brief**, then try **Audit**. The tool withholds both answers until the host refreshes the queue.

The local MCP server accepts one note ID and returns the attention state and permitted reason. It checks the current publication and every pinned ticket on each call. Only the host can change permissions, confirm delivery or act on the result.

[Connect a coding assistant](docs/review-tool.md) · [Node.js client](integrations/node/README.md#ask-why-one-review-changed-over-mcp) · [Compare with direct job records](experiments/review_tool/RESULTS.md)

## Keep yesterday's correction separate from today's verdict

A failure at revision 3 deserves a review even if revision 4 passed. Neither event proves that the live build passes. The host can [render the checked event](docs/review-report.md) and compare a proposed answer without displaying model text.

```sh
d="$(mktemp -d)"
PYTHONPATH=src python3 examples/review_tool_demo.py --write-case "$d"
PYTHONPATH=src python3 -m premisewire observer report "$d/feed.json" \
  --database "$d/desk.db" --case reviewtool --reviewer mira --id brief \
  --expected "$(cat "$d/expected.txt")" --pending "$d/pending.json" --packets "$d/packets.json"
```

In this example Mira saw the failure, so her report describes the recovery and asks for a separate current check. Add `--proposal -` to compare a JSON claim on stdin. The host rechecks the pinned tickets after reading it. A stale queue yields no report.

In a [paired trial of two local models](experiments/retelling/RESULTS.md), neither model produced a fully correct claim on any of 48 held-out notes with either input. The direct template matched all 48 reference claims. Use the verified fields for the report.

## Fill one cell from a checked correction

Mira saw a failure. What status came next? The host can answer from her review without asking a model to copy the right value.

```sh
d="$(mktemp -d)"
PYTHONPATH=src python3 examples/review_tool_demo.py --write-case "$d"
PYTHONPATH=src python3 -m premisewire observer destination "$d/feed.json" \
  --database "$d/desk.db" --case reviewtool --reviewer mira --id brief --field status \
  --expected "$(cat "$d/expected.txt")" --pending "$d/pending.json" --packets "$d/packets.json"
```

The result says `supported` at revision 3 and leaves the live status unverified. In the [direction study](experiments/direction/RESULTS.md), the larger local model missed every held-out receipt expiry even when the record showed only the answer. Use the [CLI, Python or Node.js reader](docs/review-direction.md) to deliver a historical value.

## Pass a correction without copying its value

A drafting assistant can assemble a report from opaque references. The receiving host chooses which facts belong in each cell and checks them together when the report arrives.

```sh
d="$(mktemp -d)"
export PYTHONPATH=src
python3 -m examples.review_tool_demo --write-case "$d"
echo '[{"id":"brief","field":"status"},{"id":"audit","field":"receipt_current"}]' > "$d/slots.json"
read_review() {
  operation="$1"
  shift
  python3 -m premisewire observer "$operation" "$d/feed.json" \
    --database "$d/desk.db" --case reviewtool --reviewer mira \
    --expected "$(cat "$d/expected.txt")" --pending "$d/pending.json" \
    --packets "$d/packets.json" --slots "$d/slots.json" "$@"
}
read_review refs > "$d/draft.json"
read_review resolve-refs --draft "$d/draft.json"
```

Only `draft.json` crosses the drafting boundary. The host fills in the recovery and the expired receipt. A different note, an unapproved order or a stale queue produces no report. If you already have a fixed layout, `read_review values` fills it directly.

Run `python3 -m examples.review_refs_demo > refs.html` in the same shell. Open the page, choose **Revoke access**, then compare the unchecked copy with the checked methods.

[Use references](docs/review-refs.md) · [Node.js](integrations/node/README.md#pass-a-review-by-reference) · [19 scripted cases](experiments/review_refs/RESULTS.md) · [Model comparison](experiments/ref_copy/RESULTS.md)

The [LangGraph replay](integrations/langgraph/README.md) pauses and resumes four versions of the same workflow. [Compare existing options](docs/alternatives.md) before choosing a handoff design.

## Resume after a restart

A drafting process can save only a selection from an approved menu. A second process verifies the saved bytes and the current queue. Continue in the shell above with a private POSIX directory. Here the writer selects the full menu.

```sh
pin="$(python3 -m premisewire observer save-draft --offered "$d/draft.json" \
  --draft "$d/draft.json" --checkpoint "$d/paused")"
read_review resume-refs --checkpoint "$d/paused" --digest "$pin"
```

Keep the digest in trusted job state. Retrying the same input is safe. A different draft cannot replace the file. In the [restart comparison](experiments/restart/RESULTS.md), a versioned SQLite lookup matched all 19 outcomes. The references avoided its private handle table. Both designs rely on the same fresh review data.

[Try a changed queue](docs/review-checkpoint.md) · [Receive in Node.js](integrations/node/README.md#resume-a-python-checkpoint) · [Inspect SQLite workflow history](integrations/langgraph/README.md)

## Recover a lost delivery reply

A worker deposits a report in a local review inbox, then exits before the sender learns it arrived. The sender can recover the receipt without depositing a second copy. If someone revokes access in the meantime, the receiver can still verify that the report arrived but cannot reopen the answers. Both workers must share one trusted SQLite review database.

[Run the lost reply example](docs/review-delivery.md) · [Read in Node.js](integrations/node/README.md#recover-a-local-review-delivery) · [Compare an ordinary outbox](experiments/delivery/RESULTS.md)

## Exchange a review between independent agents

Each agent keeps its own review database, evidence and permissions. The producer sends an opaque offer as plain JSON or an Agent2Agent artifact. The recipient checks both desks before it opens the report. It can still recover a lost receipt when the producer goes offline.

Run a correction through two local CLI processes. Open the generated HTML file to compare what happens when a withdrawal overtakes a confirmation or arrives too late.

```sh
PYTHONPATH=src python3 -m examples.exchange_pipe
PYTHONPATH=src python3 -m examples.exchange_demo > exchange.html
```

In [30 scripted reads](experiments/exchange/RESULTS.md), a direct local lookup returned ten answers after the other desk changed. Checking both desks reduced that count to one and withheld three reports while both desks still agreed. The remaining stale answer demonstrates the gap between a producer check and receipt of its response. The local experiment uses independent processes and authenticated peers supplied by the test host.

[Run the Python example](docs/review-exchange.md) · [Use a Node.js producer](integrations/node/README.md#offer-a-review-to-an-independent-recipient) · [Check an A2A task with the SDK](integrations/a2a/README.md)

## Recover withdrawals after a producer restart

A build assistant sends three reports and then revokes access to one note. Its process stops before it tells anyone. The [producer outbox](docs/review-outbox.md) remembers which reports depended on the note, including a report that only displayed a neighboring field. The new worker can withdraw both reports and leave the independent one available.

```sh
PYTHONPATH=src python3 -m examples.outbox_pipe
PYTHONPATH=src python3 -m examples.withdrawal_demo > withdrawals.html
```

Open `withdrawals.html` to follow the lost reply and try a broken connection. In [12 local scenarios](experiments/withdrawals/RESULTS.md), both a custom application outbox and PremiseWire reached 21 of 22 affected tasks in two passes. Adding either to live checks reduced stale reads after known changes from seven to two. Both missed an update the producer never saw. [Compare the cost of polling and registration](experiments/withdrawals/COST.md).

## Let a Node.js agent receive a Python review

A build agent approves a read. Before its reply reaches the release agent, someone withdraws permission. Open `recipients.html` to change the order of delivery and compare Python and Node.js side by side.

```sh
PYTHONPATH=src python3 -m examples.receiver_pipe
PYTHONPATH=src python3 -m examples.recipient_demo > recipients.html
```

Run these commands on macOS or Linux with Node.js and `node:sqlite`. In [12 local scenarios](experiments/recipients/RESULTS.md) both recipients made the same decisions with JSON and A2A. Both withheld a report when the withdrawal reached the intended task during the check. Both returned a stale report when the notice arrived late or went to another task. [Connect a recipient and recover after a worker exits](docs/review-receiver.md).

## Can a model choose the right follow-up?

In the Quill example, a build passes, times out and passes again. The review rules flag the interruption in passing results. Both small models recommended keeping the note, even when shown the checked decision.

```sh
PYTHONPATH=src python3 -m experiments.routing.explorer > routing.html
```

Open `routing.html` to compare two models, inspect the evidence and move the answers between letters. Across 48 held-out notes, Qwen3 1.7B made eight exact decisions using job records and eight using selected fields. Supplying the checked decision raised its score to ten. The direct checker matched the job-based reference on all 48. Keep the [review decision](docs/recheck.md) under host control.

[See the paired results and limits](experiments/routing/RESULTS.md) · [Replay the saved calls](experiments/routing/RESULTS.md#replay-without-models)

## Check an AI draft before sharing it

Open **Review** in Studio. In the repair visit example, the assistant misread an inconclusive schedule update and a withdrawal. Set `scheduler:1` to **Unclear**, then set `scheduler:3` to **Withdraw** and choose `report:scheduler:2`. Either correction alone leaves the visit supported. Together they show the assignment is unknown. Check the target and save your choices to resume later or show a read-only summary to another agent.

[Try the review workflow](docs/review.md) with your own reports. Studio, Python and the CLI keep suggestions separate from the evidence log. The [optional MCP tool](docs/mcp.md#inspect-a-proposed-review) gives an agent the decision and outstanding questions without exposing source text.

On [60 prior study cases](docs/review-transfer.md), a simulated reviewer with perfect answers checked 192 of 227 reports, including withdrawal targets, and matched full-review verdicts. Some unchecked labels were still wrong. The study counted inspections. Human time and willingness to pay remain open questions.

## The language

```text
wire 1 build.42
source ci tests.pass
source qa tests.pass
rule ship release.ready <- tests.pass
rule hold !release.ready <- !tests.pass

ci:1 + tests.pass "Run 11 passed"
qa:1 + !tests.pass "Device check failed"
qa:2 - qa:1 "The device ran build 41"
```

`+` records a claim, `!` expresses a negative claim, and `-` withdraws one specific observation. Missing evidence leaves a question open. No later message silently wins a disagreement. A rule can require several observations using `&`. The runtime computes four states, retains the supporting IDs, and searches for small sets of unresolved observations that would settle a goal.

## What should the agent ask next?

In Studio choose **Delivery review**. The first question is whether the shipment went directly to its destination. The answer alone cannot verify delivery. It tells the reviewer which receipt to check next. Advance to event two, where a depot receipt establishes delivery, then event three, where the depot withdraws it. At event four select **Skip for now** to see which evidence could replace an unavailable depot receipt. A skip only affects the current investigation. The exported history stays unchanged.

```sh
premisewire example delivery > delivery.pw
premisewire investigate delivery.pw delivery.verified --step 0
premisewire investigate delivery.pw delivery.verified --step 4 --unavailable depot.receipt
```

The Python [`investigate` API](docs/semantics.md#choosing-the-next-question) and [`next_question` MCP tool](docs/mcp.md#find-the-next-question) expose the same comparison. Up to seven open inputs, the planner minimizes the average number of questions under equal costs and three equally likely replies. Larger cases use a bounded search. Suggested answers never enter the evidence log.

Across [405 synthetic reviews](docs/questions-results.md), the planner reproduced all four-state verdicts using 945 questions. That was 8.7% fewer than following dependency order and 1.9% fewer than the best fixed order for each workflow. In 223 reviews the full evidence still left the result unknown or conflicted.

## Which claims would change this decision?

Run `premisewire impact review.pw release.ready --step 4` against the bundled example. The release is undecided. Withdrawing CI's pass would leave the failure uncontested and refute readiness. Withdrawing QA's failure instead would restore support. The command checks every active claim independently without writing a retraction.

Python clients can call `impact(policy, events, goal)`. An MCP client's `inspect_state` response includes the same single-withdrawal outcomes in a bounded summary. [How the analysis works](docs/semantics.md#single-withdrawal-impact)

## Exchange a decision

Use one policy and one writer per agent stream. Each receiving process validates a packet against its own policy, rejects divergent history, and can persist the merge in a SQLite transaction.

```python
from pathlib import Path
from premisewire import cursor, load_packet, packet, parse, receipt, verify

policy, events = parse(Path("review.pw").read_text(encoding="utf-8"))
local = events[:3]
old = receipt(policy, local, "release.ready")
message = packet(policy, events[:4], since=cursor(policy, local))
local = load_packet(policy, local, message, writers={"qa"})
print(verify(policy, local, "release.ready", old))
# current=False, status=unknown, added=['qa:1']
```

Use `pack(policy, events, since=cursor(policy, local))` for a [compact binary frame](docs/protocol.md#binary-frames). The same `load_packet` accepts either encoding. In the bundled seven-event example, binary used 346 bytes and compact JSON used 1,491. [Compare compressed formats, batching and reverse traffic](docs/transport-results.md) before choosing.

A receipt tracks active facts along **every path to the goal**. Unrelated changes leave it current. Replacing a relevant observation can invalidate it even when the verdict stays the same. Check the full history digest separately if intervening events matter.

## Recover a missed correction

Two persistent replicas can resume a transfer after a restart, including when the receiving process committed the correction but its reply never reached the sender.

```python
from premisewire import Replica

producer = Replica("producer.db", policy)
consumer = Replica("consumer.db", policy)
producer.receive(packet(policy, events[:1]), writers={"ci"})
delivery = producer.retry("review") or producer.prepare("review")
if delivery is not None:
    ack = consumer.receive_ack(delivery, writers={"ci"})
    if not producer.confirm("review", ack):
        raise RuntimeError("Reply no longer matches the pending delivery")
```

Run `python examples/relay.py` to see the correction path. A local receipt can remain current while a new observation is in transit. If a writer has announced a required checkpoint, use `consumer.snapshot(require=checkpoint)` to refuse an older view. The host supplies authentication, transport and retry scheduling. See the [delivery protocol](docs/protocol.md#acknowledged-delivery) and [recovery experiment](docs/recovery-results.md).

## Use it from other systems

| Task | Start here |
| --- | --- |
| Understand the evaluation and bounded search | [Reasoning semantics](docs/semantics.md) |
| Exchange updates or implement a compatible producer | [Protocol v1](docs/protocol.md) and [Node.js 22+ writer](integrations/node/README.md) |
| Test a correction across persistent replicas | [Two writers and a reviewer in a local demo](examples/relay.py) |
| Let a model query and simulate evidence | [Read-only MCP tools](docs/mcp.md) |
| Connect decisions and follow a correction across agents | [Network language](docs/network.md) and [Node.js trace verifier](integrations/node/README.md#verify-a-correction-across-agents) |
| Decide when to wait for missing evidence | [Guarded receipt](docs/checkpoint.md) and [Node.js checkpoint comparison](integrations/node/README.md#check-the-recipients-writer-histories) |
| Record a review at its evidence source and verify it later | [Acceptance and archival](docs/acceptance.md) and [Node.js verifier](integrations/node/README.md#verify-an-authoritys-saved-decision) |
| Decide if an archived citation still applies | [Current assessment](docs/temporal.md) and [Node.js reader](integrations/node/README.md#check-whether-an-archived-decision-still-applies) |
| Keep a checked answer visible during an agent disagreement | [Typed claim, explanation and MCP tool](docs/brief.md) and [comparison](docs/brief-results.md) |
| Compare manual and assisted review with independent labels | [Paired trial](docs/trial.md) and [scripted checks](docs/trial-results.md) |
| Track a recommendation across GitHub Actions attempts | [Offline comparison](docs/reruns.md) and [release review pilot](docs/pilot.md) |
| Reproduce the model trial and byte counts | [Experiments and limitations](experiments/README.md) |

## Evidence and development

In the [receiver study](experiments/receiver/RESULTS.md), Qwen3 1.7B chose the correct review step on 85 of 360 calls using compact JSON and 103 using the same information in prose. The verified receiver and a conventional reader both matched the prescribed step in all 60 cases. Inspect case `r4044` in the offline explorer to see why even a stable model answer can leave a stale citation in place.

```sh
PYTHONPATH=src python3 -m experiments.receiver.explorer > /tmp/premisewire-receiver.html
```

The [held-out transfer study](experiments/transfer/RESULTS.md) tested 60 new reviews across three policies with two local models. With identical extracted labels, a conventional Python checker and PremiseWire agreed in all 240 comparisons. Both inherited the same classification errors. In one run, 12 correct verdicts concealed incorrect report labels. Keep suggested readings separate from confirmed observations.

Generate an interactive, offline review of the recorded predictions without downloading models. Open the resulting HTML file and select repair case `r7921` with the 0.6B model to see why correcting one report can leave a false approval in place.

```sh
PYTHONPATH=src python3 -m experiments.transfer.explorer > /tmp/premisewire-transfer.html
```

A [paired comparison](experiments/paired.md) on the release cases found a purpose-built Python dictionary matched all 404 verdicts, including invalid ones. The engineering question is whether portable rules, shared evidence and traceable corrections reduce work across different applications. The [roadmap](ROADMAP.md) defines how to test that.

## Scope of v0.92.0

This developer preview targets a small case with explicit rules and known participants. It implements external symbolic reasoning that a model can use. Model internals and weights remain unchanged. A valid proof establishes what follows from the recorded observations. It cannot establish whether an observation was truthful.

A host must authenticate senders, enforce access, select the right session and handle delivery. Treat evidence as untrusted data. Hashes detect mismatches, and anyone with a copy can compute them. Keep the service on loopback. The package supplies no hosted storage, account system, encryption, distributed consensus or release authority. Do not automate consequential actions based on a verdict alone.

Run the suite with `PYTHONPATH=src python3 -m unittest discover -s tests -v`. Node.js 22+ enables the cross-runtime tests. Continuous integration builds and tests an installed wheel on Python 3.11–3.14 with [two test workers](docs/parallel-tests.md).

Available for research review. No public distribution license has been granted.
