# Check what the worker actually saved

QA saw Unit pass before Build. The release worker's two polls show only
that both jobs passed between polls. The earlier [explanation](build-explanation.md)
says the evidence might match. An authorized read of the release worker's
own journal establishes that it published the two results together. The
two workers reached the same passing verdict from different histories.

`answer-build` preserves the original comparison. It returns a separate
finding for one verified relation. It cannot grant release approval.

For a reviewer returning later, [save a bookmark and refresh the answer](build-refresh.md). This checks the current archive even when a cached projection would still reproduce the original result.

## Run the handoff

From the checkout with PremiseWire installed, run the following blocks
in the same shell. All inputs are synthetic. The [example](../examples/build_answer_demo.py)
creates a fresh SQLite journal and plays the part of a trusted host. It
retains the journal's target at publication, then allows one question.
Keep these permissions separate from incoming messages in a real system.

```sh
d=$(mktemp -d)/review
python3 -m examples.build_answer_demo "$d"
premisewire answer-build --left "$d/start.json" "$d/unit.json" "$d/final.json" \
  --right "$d/start.json" "$d/final.json" --expect "$d/context.json" \
  --explanation "$d/explanation.json" --grant "$d/grant.json" \
  --record "$d/record.json" --text
```

Look for “The desk saved jobs 2 and 1 together.” The job numbers follow
the trusted context's ordered list. Capture numbers start at one on each
worker. Try another new directory with `--scenario before`, `after` or
`gap` on the example generator.

| Local save record | Answer | Updated evidence in this example |
| --- | --- | --- |
| Unit first | before | same |
| Joint publication | together | different |
| Build first | after | different |
| Only a gap was retained | null | uncertain |

To pass the result to a second worker, write the exact bytes. The receiving
command rechecks the explanation against the two histories and uses its own
authorized record. Here both use files from the same fixture.

```sh
check_archive_answer() {
  premisewire answer-build --left "$d/start.json" "$d/unit.json" "$d/final.json" \
    --right "$d/start.json" "$d/final.json" --expect "$d/context.json" \
    --explanation "$d/explanation.json" --grant "$d/grant.json" \
    --record "$d/record.json" "$@"
}
check_archive_answer > "$d/answer.json"
check_archive_answer --verify "$d/answer.json" --text
export REVIEW="$d"
```

## Verify from the original SQLite journal in Python

The trusted archive service can reopen its [journal](journal.md) in
read-only mode. This checks the worker and the authorized journal pin, the
final event set and every observed prefix. A poll may fall inside a gap.
A recorded atomic commit cannot be split. If either job lacks a known
publication number, the answer remains unknown. No SQLite data is sent.

```sh
python3 - <<'PY'
import os
from pathlib import Path
from premisewire import read_build_publications, verify_build_answer
from premisewire.protocol import decode

root = Path(os.environ["REVIEW"])
def data(name):
    return (root / (name + ".json")).read_bytes()
def load(name):
    return decode(data(name))

a = [load(name) for name in ("start", "unit", "final")]
b = [a[0], a[-1]]
explanation, context = data("explanation"), load("context")
permission, grant = load("permission"), load("grant")

def lookup():
    return read_build_publications(root / "release.sqlite", explanation, a, b,
                                   expected=context, permission=permission)

checked = verify_build_answer(data("answer"), explanation, a, b,
                              expected=context, grant=grant, lookup=lookup)
print(checked["original"]["evidence"], checked["updated"]["evidence"])
PY
```

For a sender, call `answer_build(explanation, a, b, expected=context,
grant=grant, lookup=lookup)` and encode the dictionary with
`canonical(result).encode()`. For terminal output, `render_build_answer`
accepts the same arguments as `verify_build_answer` and rechecks the input.

## Verify with a local projection in Node.js

The [Node.js reader](../integrations/node/build-answer.mjs) takes an
already authorized local record. The projection can also come from a
synchronous host lookup. Node.js 22+ is required for this example.

```sh
node --input-type=module <<'JS'
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { verifyBuildAnswer } from './integrations/node/build-answer.mjs';

const bytes = name => readFileSync(join(process.env.REVIEW, name + '.json'));
const local = name => JSON.parse(bytes(name)); // Trusted local fixture only
const left = ['start', 'unit', 'final'].map(local);
const r = verifyBuildAnswer(bytes('answer'), bytes('explanation'), left,
  [left[0], left[2]], local('context'), local('grant'), () => local('record'));
console.log(r.original.evidence, r.updated.evidence);
JS
```

Both readers print `uncertain different`. The optional
[Agent2Agent adapter](../integrations/a2a/ANSWER.md) carries the same bytes.

## What the host must supply

Start with the exact, independently pinned [build context](build-review.md)
and a verified explanation with an open question. In the following contracts
`H(value)` is the lowercase SHA-256 of its canonical JSON bytes. The archive
identifier matches `[a-z][a-z0-9_-]{0,47}`. Revision and save numbers are
integers from 1 through 9,007,199,254,740,991. Each record and permission
uses exactly the listed fields.

| Object | Format | Other fields |
| --- | --- | --- |
| Worker journal permission | `premisewire/build-archive/1` | `archive`, `revision`, `explanation = H(report)`, `target` from a trusted publication |
| Local projection | `premisewire/build-publications/1` | `archive`, `revision`, `explanation`, the report's exact `question` and `first` |
| Grant to use the projection | `premisewire/build-lookup/1` | `archive`, `revision`, `explanation`, `record = H(projection)` |
| Transferable answer | `premisewire/build-answer/1` | `explanation`, `grant = H(grant)`, `question`, `answer`, `original`, `updated` |

Use a dedicated journal for the selected worker (`left` or `right`), run,
attempt and job selection. The archive service must have permission to
inspect the entire journal. It checks the journal permission before opening
the database. A group marked `commit` must represent an actual local atomic
publication. Replaying multiple groups in one transaction cannot establish
that provenance. Protect the permission and journal target independently.

For another archive backend, project `first` as two local sequence numbers
in **question order**, each identifying the first atomic publication of
that decisive result during the requested interval. Lower means earlier.
Equal means the same save. Use JSON `null` when the archive has no reliable
position. Never use GitHub timestamps, poll indices or a hypothetical
example. Invalid data, an unreadable archive and missing permission stop
the operation. Only a checked record can establish a missing position.

The host issues a grant for that projection after checking permission.
The recipient must obtain its own trusted copy. Computing a grant from
untrusted data lets the sender choose the answer. Hashes alone cannot
establish trust. A host that already holds the projection can grant a read
of the cached value. The Python example instead reopens the pinned journal
inside the callback. Both readers verify the explanation and permission
before one callback per operation and check their inputs again afterwards.
A hop with a changed grant or a new poll, even a duplicate, needs a new
explanation or permission as applicable.

## Limits

* The answer reveals the relation, counts, question and fingerprints.
  It omits the local numbers and archive name. Fingerprints can be
  correlated or guessed for small input spaces. Treat packets as private.
* Only relative order constrains the new counts. Magnitudes, other job
  positions and gaps between numbers have no effect. The original verdict
  is preserved. Compatible orders on both workers can still differ.
* The CLI reads local snapshots. Keep files and the authority behind them
  stable through verification and use. Replaying an entire old trusted
  bundle can reproduce a historical result. The library cannot detect a
  newer external decision that the host failed to supply.
* Grant, archive projection and answer are each limited to 4,096 bytes.
  The [explanation limits](build-explanation.md#scope-and-trust) also apply.
  One file may be `-` for stdin. Use unmodified canonical answer and
  explanation bytes without a trailing newline. A failed check exits 2
  with no result. Exit 0 also covers a disagreement or uncertainty.

The [paired study](../experiments/build_answer/RESULTS.md) compares a
local script, this handoff and a repeated poll. The direct script tied
the handoff given the same evidence.

If a complete first answer still leaves the evidence uncertain, you can
[plan a second question](build-followup.md) before authorizing another
read. A missing first position needs better evidence for that first check.
