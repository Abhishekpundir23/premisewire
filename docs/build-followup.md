# Did both desks save the results in the same order?

QA and release both saw two queued jobs at the first poll and two passing
jobs at the last poll. [Checking the QA archive](build-answer.md) tells us
that QA saved Build before Unit. Release could have saved Build first,
saved both together or saved Unit first. One more question can settle the
comparison if the release journal kept those positions.

## Try four possible histories

From the checkout with PremiseWire installed, run the blocks in one shell.
The [demo](../examples/build_followup_demo.py) plays the part of both
archive owners. It records synthetic saves in two SQLite journals and
reopens them to check both answers. Everything stays local.

```sh
workdir=$(mktemp -d "${TMPDIR:-/tmp}/build-review.XXXXXXXX")
for scenario in before together after gap; do
  python3 -m examples.build_followup_demo "$workdir/$scenario" --scenario "$scenario"
done
```

The scenario controls what the release desk **records**. Each check gets
the same two polls, the same first answer and the same plan.

| Release journal | Second answer | Evidence after both checks |
| --- | --- | --- |
| Build saved before Unit | `before` | `same` |
| Both saved in one transaction | `together` | `different` |
| Unit saved before Build | `after` | `different` |
| Only a gap retained | `null` | `uncertain` |

With a recorded gap, the first finding stands. Missing permission or a
failed read stops the check. The build passes in all four cases. A comparison of
save order cannot approve a release or tell us when GitHub ran a job.

## Reproduce the handoff with the CLI

Pick the case where release saved the two jobs together. Check the first
answer and request a plan. This step uses only QA's authorized record.

```sh
d="$workdir/together"
check_build_pair() {
  local action=$1
  shift
  premisewire "$action" --left "$d/start.json" "$d/final.json" \
    --right "$d/start.json" "$d/final.json" --expect "$d/context.json" \
    --explanation "$d/explanation.json" --previous "$d/previous.json" \
    --grant "$d/grant.json" --record "$d/record.json" "$@"
}
check_build_pair plan-build-followup > "$d/request.json"
check_build_pair plan-build-followup --verify "$d/request.json" --text
cmp "$d/plan.json" "$d/request.json"
```

The plan asks the right desk about jobs 1 and 2, Build and Unit in the
trusted context, between polls 1 and 2. It requests two additional local
positions because QA's numbers tell us nothing about release's saves.
Inspect the possible answers before deciding whether to allow that lookup.

The demo host has already authorized this particular plan at the release
desk. Recompute the reply locally and verify the one produced by Python.

```sh
check_release_answer() {
  check_build_pair answer-build-followup --plan "$d/request.json" \
    --next-grant "$d/next-grant.json" --next-record "$d/next-record.json" "$@"
}
check_release_answer > "$d/reply.json"
check_release_answer --verify "$d/answer.json" --text
cmp "$d/answer.json" "$d/reply.json"
```

The two packets should match byte for byte. The release desk saved the
results together, so the histories differ. Keep the original machine
output for verification. Text output and JSON with a trailing newline
cannot be used as packets. Plans and replies each have a 4,096-byte
limit. At most one input can use `-` for stdin. For the answer command,
`--record` needs a file so the reader can check it again. A failed check
exits 2 with no result. Exit 0 also covers disagreement and uncertainty.

## Verify the reply in Node.js

A second reader can check the exact same bytes using its local copies
of both records. Run this optional step with Node.js 22 or later. Here
the files all come from one trusted fixture.

```sh
node --input-type=module - "$d" <<'JS'
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { verifyBuildFollowupAnswer } from './integrations/node/build-followup.mjs';

const bytes = name => readFileSync(join(process.argv[2], name + '.json'));
const local = name => JSON.parse(bytes(name));
const polls = [local('start'), local('final')];
const checked = verifyBuildFollowupAnswer(
  bytes('reply'), bytes('request'), bytes('previous'), bytes('explanation'),
  polls, polls, local('context'), local('grant'), () => local('record'),
  local('next-grant'), () => local('next-record')
);
console.log(checked.answer, checked.updated.evidence);
JS
```

Expect `together different`. The callbacks must return the requested
records synchronously.

## What each party needs

* **Reviewer.** Start with a verified first answer that supplies a known
  relation and still leaves the evidence uncertain. A missing first
  position needs better evidence before planning. Verify the plan against
  your own trusted context, original explanation, answer and first grant.
* **Archive owner.** Check that the new question is permitted. Use the
  [archive permission, publication record and grant](build-answer.md#what-the-host-must-supply)
  formats again. For the second lookup the `explanation` field holds the
  lowercase SHA-256 of the exact canonical **plan** bytes. The record uses
  the plan's question. Pin the journal independently and grant access to
  the checked record only. A hash supplied by the sender cannot grant access.
* **Recipient.** Obtain each grant and record from a trusted source.
  Verify the reply using both. Keep the journals, permissions, grants and
  local publication numbers private. The plan and reply still reveal
  fingerprints, counts and information about save order. Share only with
  authorized recipients.

The CLI uses the two local record files. The demo's Python callbacks
reopen the approved journals with `read_build_publications` and
`read_build_followup_publications`. The answer check reads the first
record before and after the second lookup. Keep both permissions and
records stable through use. A complete old file set can reproduce a
historical result after an archive changes. Obtain current approvals and
repeat the check before relying on the result.

For larger builds the plan can ask about another pair. Reusing a job on
the same desk requires a consistent position. Two answers from one desk
must refer to the same archive and revision. Only relative order narrows
the possible histories. A complete second answer can still leave several
histories possible. See [how the planner counts histories and ranks
questions](build-followup-counts.md). The
[paired study](../experiments/build_followup/PLAN.md) describes how to
compare this choice with taking the first available pair or reading every
position.

## Return to this review later

[Save a protected bookmark](build-reopen.md) while both permissions
are active. Reopen the review against current approvals and journals
before displaying a saved second answer again.
