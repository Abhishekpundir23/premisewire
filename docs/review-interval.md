# Did the checks stay green?

A reviewer sees a pass, pauses and comes back to another pass. They need three different answers before quoting the original report.

| Observed history from the passing checkpoint | Passing now | Passed throughout | Original evidence matches now |
| --- | --- | --- | --- |
| Same jobs, only workflow metadata changes | yes | yes | yes |
| Every attempt passes after a rerun | yes | yes | no |
| Failure followed by a successful rerun | yes | no | no |
| Missing attempt followed by a pass | yes | unknown | no |
| Outage then identical evidence returns | yes | unknown | yes |
| Failure then an outage | unknown | no | unknown |

Here “now” means the last observation in the independently authorized history. The checker has no access to live GitHub state.

## Compare matching pairs

From the checkout, create a self-contained page in Python 3.11–3.14.

```sh
PYTHONPATH=src python3 -m examples.interval_demo > intervals.html
```

Open `intervals.html` and compare the two histories. Switch between job rows, receipt tables, prose and verdicts at either end. Try changing the question while keeping the history fixed. The page shows verified answers without any model predictions by default. [Read the comparison](../experiments/interval/RESULTS.md) for the separate local model test.

## Verify one handoff

Run the following three blocks in the same shell from the checkout. The first block writes one synthetic example in a temporary directory. In a service, keep the original [observer head](observer.md) when a reviewer sees a pass. Obtain the case, target digest and current grant independently through your authenticated host. Never trust a digest or a permission supplied by the agent that delivers the feed.

```sh
set -eu
export PYTHONPATH=src
work="$(mktemp -d)"
export work
export expected=3618dfa6cc5a68dbb0b4acc2b66ca230d6d69ea875fc5d5d106669159dda69cd
python3 - <<'PY'
import os
from pathlib import Path
from experiments.interval.corpus import cases
from premisewire import canonical

folder = Path(os.environ["work"])
example = next(c for c in cases() if c.block == 1 and c.scenario == "recovered1")
for name, data in [("opening", example.opening), ("feed", example.feed)]:
    (folder / name).write_text(canonical(data) + "\n", encoding="utf-8")
PY
python3 -m premisewire observer interval "$work/feed" --opening "$work/opening" \
  --case run-7400210 --expected "$expected" --grant both
```

The result includes `"current":"yes"`, `"continuous":"no"` and `"citation":"no"`. The failure occurred at observation three. Observation four passed with different evidence. A successful check exits 0 even when it finds a failure. Read the individual answers. In the default JSON mode an explicit `status`, `receipt` or `none` grant yields only `{"action":"deny"}` and exits 1 without reading either file. Invalid data or arguments exit 2 with no answer. Only one input can be standard input (`-`) on an authorized read.

### Python

```sh
python3 - <<'PY'
import os
from pathlib import Path
from premisewire import canonical
from premisewire.protocol import decode
from premisewire.review_interval import review_interval

folder = Path(os.environ["work"])
answer = review_interval(
    (folder / "feed").read_bytes(), case_id="run-7400210",
    expected=os.environ["expected"], opening=decode((folder / "opening").read_bytes()),
    grant="both",
)
print(canonical(answer))
PY
```

### Node.js

```sh
node --input-type=module <<'JS'
import { readFileSync } from 'node:fs';
import { reviewInterval } from './integrations/node/review-interval.mjs';

const read = name => readFileSync(process.env.work + '/' + name);
const result = reviewInterval(read('feed'), {
  caseId: 'run-7400210', expected: process.env.expected,
  opening: JSON.parse(read('opening')), grant: 'both'
});
console.log(JSON.stringify(result));
JS
```

## Reading the answers

The opening must identify a passing capture at its exact position in this history. The reader validates the feed, prefix digest and observation fingerprint. It checks every observation from that position through the final revision, including both endpoints. A single passing observation is a valid interval. A missing attempt number, outage or unresolved check blocks a claim that the checks stayed green. Any observed failure settles that question even if later observations are missing.

A receipt covers the attempt and the decisive required job evidence. A change in unrelated workflow metadata can leave that receipt intact. `citation` compares the two receipts only. A missing final observation makes it unknown. Use [patch inspection](run-patch.md) to locate the intervening changes. Rebuild a patch into a complete feed before asking about an interval.

Require `both` for this combined report. The host must establish permission to inspect the **whole** interval before it loads any evidence. The reader accepts the other recognized grants (`status`, `receipt`, `none`) solely to return a denial. It does not authenticate callers, renew expired access, publish a review, authorize a merge or detect changes that the collector never recorded. Use a fresh permission and live state check at the time of an action.

## Send an executable statement to another agent

Use the same temporary directory and trusted inputs. The sender creates a PremiseWire document. The recipient independently reconstructs it, compares the exact bytes, and emits its own verified copy. Ask the reasoning engine about that copy.

```sh
check_premisewire_interval() {
  python3 -m premisewire observer interval "$work/feed" --opening "$work/opening" \
    --case run-7400210 --expected "$expected" --grant both "$@"
}
check_premisewire_interval --wire > "$work/sent.pw"
check_premisewire_interval --verify-wire "$work/sent.pw" > "$work/local.pw"
cmp "$work/sent.pw" "$work/local.pw"
python3 -m premisewire ask "$work/local.pw" checks.recovered
python3 -m premisewire ask "$work/local.pw" report.unchanged
node --input-type=module <<'JS'
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { verifyIntervalWire } from './integrations/node/interval-claims.mjs';
const read = name => readFileSync(process.env.work + '/' + name);
const host = { caseId: 'run-7400210', expected: process.env.expected,
               opening: JSON.parse(read('opening')), grant: 'both' };
const local = verifyIntervalWire(read('sent.pw'), read('feed'), host);
assert.equal(local, read('local.pw').toString('utf8'));
JS
```

In this example `checks.recovered` is supported and `report.unchanged` is refuted. The program contains these rules.

```text
rule restored checks.recovered <- checks.pass & !checks.steady
rule same report.unchanged <- checks.pass & checks.steady & citation.matches
```

The exclamation mark indicates explicit negative evidence. Unanswered questions produce no assertion of either sign. An outage by itself cannot prove a recovery. A failure followed by a pass can. The phrase “unchanged” refers only to these three conditions. Workflow metadata and other reports can change independently. Neither goal grants permission to act.

Each document is a standalone snapshot. It includes the case, starting revision, final revision and target digest even if all answers are unknown. Never append snapshots together. Obtain a fresh grant and independently trusted opening and target at the receiving side. Use only the returned local copy for the query. A successful parse alone cannot authenticate evidence. Rechecking detects even a valid program with a changed rule or another observation interval. This comparison requires the original feed or a verified reconstruction. A recipient with all those inputs can also compute the answers directly.

Python exposes `interval_wire(feed, **host)` and `verify_interval_wire(proposed_bytes, feed, **host)` in [interval_claims.py](../src/premisewire/interval_claims.py) with the same keyword arguments as `review_interval`. Node exports `intervalWire` and `verifyIntervalWire` in [interval-claims.mjs](../integrations/node/interval-claims.mjs). Supply the exact UTF-8 bytes including the final newline. The verifier returns a local string on success, raises on mismatch and returns `None` or `null` on denial. Either CLI statement option exits 1 with **no output** on denial. A bad statement exits 2. Check the exit code before using the file.
