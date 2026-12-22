# Which original save would settle this review?

Two agents agree that a build passed. QA saved the Unit result first, then
Build. The release reviewer saw both results in one poll. That poll tells
us when the results became visible to the collector. It cannot establish
whether the reviewer saved them together.

`explain-build` identifies **whose archive to open, which capture interval
to inspect and which two jobs to look for**. It calculates the implications
of each possible answer. It never writes an observation or grants approval.

If you have permission to inspect a worker's original saves, [check an archive answer](build-answer.md) and retain this explanation alongside the new finding.

## Try the checkout example

Run from the checkout with PremiseWire installed. The two folders below
simulate independent local copies. Use the same shell throughout.

```sh
d=$(mktemp -d)
a="$d/qa"
b="$d/reviewer"
python3 -m examples.build_review_demo "$a"
python3 -m examples.build_review_demo "$b"
premisewire pin-build --left "$a/start.json" "$a/unit.json" "$a/final.json" --left-commits \
  --right "$a/start.json" "$a/final.json" > "$d/context.json"
premisewire explain-build --left "$a/start.json" "$a/unit.json" "$a/final.json" \
  --right "$a/start.json" "$a/final.json" --expect "$d/context.json" > "$d/why.json"
premisewire explain-build --left "$b/start.json" "$b/unit.json" "$b/final.json" \
  --right "$b/start.json" "$b/final.json" --expect "$d/context.json" \
  --verify "$d/why.json" --text
```

The [trusted context](build-review.md) orders the jobs as 1 (Build) and
2 (Unit). The left desk attested to one atomic save per update. The right
desk has only snapshots. The report asks about **job 2 relative to job 1**
after capture 1 through capture 2 at the **right** desk. Look for its
original publication record. GitHub completion times alone cannot tell
you how another worker saved those results.

| What the right desk's archive establishes | Remaining conclusion about the evidence |
| --- | --- |
| Unit was saved before Build | The two histories match. |
| Both were saved together | The histories differ. |
| Unit was saved after Build | The histories differ. |
| The record is missing or inconclusive | Keep the result uncertain. |

The selected checks pass in all four cases. The diagram in the output uses
`[2] then [1]` for two saves and `[1, 2]` for one. These are possible
sequences. The original observations stay unchanged.

## Read an explanation from Python or Node.js

The host selects both histories and the expected context independently of
the received packet. For this example only, both use the fixture files.
The Python verifier returns a newly computed result. The branch below
illustrates what would follow **if** a joint save were independently known.

```sh
python3 - "$d" <<'PY'
import json, sys
from pathlib import Path
from premisewire import verify_build_explanation
root = Path(sys.argv[1])
def load(name):
    return json.loads((root / name).read_bytes())
left = [load("reviewer/" + n + ".json") for n in ("start", "unit", "final")]
right = [left[0], left[-1]]
report = verify_build_explanation(
    (root / "why.json").read_bytes(), left, right, expected=load("context.json")
)
print(report["exact"]["evidence"], report["outcomes"]["together"]["evidence"])
PY
```

The [Node.js reader](../integrations/node/build-explanation.mjs) independently
checks the same bytes. Both examples print `uncertain different`.

```sh
node --input-type=module - "$d" <<'JS'
import { readFileSync } from 'node:fs';
import { verifyBuildExplanation } from './integrations/node/build-explanation.mjs';
const read = name => readFileSync(process.argv[2] + '/' + name);
const left = ['start', 'unit', 'final'].map(n => JSON.parse(read('reviewer/' + n + '.json')));
const right = [left[0], left[2]];
const result = verifyBuildExplanation(read('why.json'), left, right, JSON.parse(read('context.json')));
console.log(result.exact.evidence, result.outcomes.together.evidence);
JS
```

Create packets with `explain_build(left, right, expected=context)` or
`explainBuild(left, right, context)` and the same encoders as
[build review](build-review.md). Python's `render_build_explanation` takes
the same arguments as the verifier and checks before it prints any fields.
An [optional Agent2Agent example](../integrations/a2a/EXPLANATION.md)
wraps the complete packet in one task response.

## What the fields establish

Each `premisewire/build-explanation/1` packet includes the same context
digest and `exact` result as `review-build`. Use the separate review
packet for job status, overall workflow outcome and general gap analysis.
Neither verifier accepts the other's packet.

* **Different evidence.** A `missing` reason gives the smallest job position
  with a decisive result on just one side. A null capture means that side
  has no decisive result for this job. Otherwise the first conflicting pair
  by ascending job position shows an opposite `order` or an indivisible
  `tie` that the other side split. The left and right arrays give the first
  decisive capture for each job in the stated order. A single reason
  establishes disagreement. Other disagreements may coexist.
* **Same evidence.** No question, examples, outcomes or reason are needed.
  Unused fields are null. Identical evidence histories can include unresolved
  checks and two histories with no decisive results.
* **Uncertain evidence.** The `question` gives one side, the two job
  positions in comparison order, and a local capture interval open at
  the start and closed at the end. All positions start at one. Repeated
  polls and phase changes count. Resolve job names using the trusted
  `required` list. The report contains no job names or file paths.
* **Examples.** Both desks could have the sequence in `examples.matching`.
  Changing only the questioned desk to `examples.alternative` produces
  a real disagreement consistent with the very same observations. The
  sequences contain just decisive job positions grouped by save.
* **Outcomes.** For each possible answer (`before`, `together`, `after`),
  `left` and `right` count remaining possible histories at each worker.
  `shared` counts those that fit both. Zero shared means different. One
  possibility on each side with one in common means same. All other cases
  remain uncertain. Counts describe possibilities without assigning odds.

## How the lookup is chosen

Order the jobs by the pair of first decisive capture numbers, breaking
ties by job position. When a shared order exists, neither worker can
require an inversion. Saving jobs with identical pairs of numbers as one
group gives a shared example. Examine adjacent jobs in that order. Prefer
a pair whose relation one of the two desks already knows. Otherwise ask
the left desk about the first pair with unknown order on both sides.
Splitting or joining the two neighbors in that interval constructs the
alternative. One answer may still leave several histories possible.

For a free batch of `n` jobs, let `F(n)` count all orders with ties.
Joining the two jobs into one item leaves `F(n−1)` ways to tie them.
Swapping the jobs divides the remaining possibilities equally between
before and after. Other batches retain their original factors. Repeat
the calculation for matching histories using the common batch when the
other desk also lacks the order. Otherwise only the answer consistent with
the other desk can retain any shared history. This works for up to 16 jobs
without listing every sequence. See the [independent checks](../experiments/build_explanation/RESULTS.md).

## Scope and trust

The [capture requirements and limits](build-review.md#what-the-report-checks)
apply. Use monotone histories of a single attempt, starting before any
decisive result. Keep the independently supplied context protected. Only use
commit mode for a documented atomic publication. A complete poll can still
combine several saves. An explanation authenticates neither party. A host
must check access and ensure any archive record belongs to this exact pair.

The CLI accepts one standard input via `-`. It limits each history to 8 MiB
and the context and packet to 1 MiB each. Machine output is canonical UTF-8
without a newline. Keep the original bytes. A failed check exits 2 with no
report. Exit 0 means the explanation was computed or verified, including
when it establishes disagreement. The text form describes the result and
cannot be used as the packet.
