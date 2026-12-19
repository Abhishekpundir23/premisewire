# Change a review rule across two agents

The release and QA services agree that a recorded failure requires review. The team adds a second condition. A change in the cited job evidence also requires review, even if every test passed. The two services can load the same approved rule file. Each service still needs its own trusted evidence, current permission, question and independently supplied policy digest.

## Try the rule change

Python 3.11–3.14 and Node.js 22 or 26 can run this replay from the checkout. It uses generated histories, makes no network requests and performs no release actions.

```sh
PYTHONPATH=src python3 -m examples.policy_demo > policy.html
```

Open `policy.html`. Compare the two decisions for a passing rerun. One rule cares only about a continuous pass. The newer rule also checks the old citation. Switch to an unchanged answer and see why matching conclusions can still come from different rules.

## Issue and verify a decision

The following blocks share the same shell. The first writes one test fixture in a temporary directory. In a real deployment use an authenticated [observer head](observer.md) and an independent current feed digest. The example pins below are specific to the checked-in policy files and the fixture. Never copy pins or grants out of an incoming message to authorize that message.

```sh
set -eu
export PYTHONPATH=src
export work="$(mktemp -d)"
export target=21cc07ed42410932f1bd114cd8d75c7cd401be53e55e39da253ff08a373e2515
export first=4ff8320659678050cc7b249891ee9f020154c2c4306eb1e6d62f393ad29ca2ca
export second=11d9add7f90c502474da7eae68f6daa8250f954d1e14cf8104d776661676841b
python3 - <<'PY'
import os
from pathlib import Path
from experiments.interval.corpus import cases
from premisewire import canonical

case = next(c for c in cases() if c.block == 1 and c.scenario == "steady1")
for name, data in [("opening", case.opening), ("feed", case.feed)]:
    (Path(os.environ["work"]) / name).write_text(canonical(data) + "\n")
PY
check_review_policy() {
  rule_file=$1
  rule_pin=$2
  shift 2
  python3 -m premisewire observer policy "$work/feed" --opening "$work/opening" \
    --case run-7400210 --expected "$target" --grant both --goal review.required \
    --rules "examples/policies/$rule_file.pw" --policy-digest "$rule_pin" "$@"
}
check_review_policy v1 "$first"
check_review_policy v1 "$first" --send stamp > "$work/earlier"
check_review_policy v2 "$second" --send stamp > "$work/current"
check_review_policy v2 "$second" --verify stamp --message "$work/current"
```

Under [v1](../examples/policies/v1.pw) the goal is refuted. Under [v2](../examples/policies/v2.pw) the rule `replacement` fires and the goal is supported. The old stamp will fail under v2 even if the same answer happens to be correct in both versions. Treat a mismatch as a reason to obtain a fresh decision. A digest alone cannot tell you which input changed.

### Node.js recipient

```sh
node --input-type=module <<'JS'
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { verifyInterval } from './integrations/node/interval-policy.mjs';
const read = name => readFileSync(process.env.work + '/' + name);
const host = { caseId: 'run-7400210', expected: process.env.target,
  opening: JSON.parse(read('opening')), grant: 'both',
  policyDigest: process.env.second, goal: 'review.required' };
const policy = readFileSync('examples/policies/v2.pw');
const check = name => verifyInterval(read(name), read('feed'), policy, host, 'stamp');
assert.throws(() => check('earlier'), /delivery differs/);
console.log(JSON.stringify(check('current')));
JS
```

### Python recipient

```sh
python3 - <<'PY'
import os
from pathlib import Path
from premisewire import canonical
from premisewire.interval_policy import verify_interval
from premisewire.protocol import decode

folder = Path(os.environ["work"])
host = dict(case_id="run-7400210", expected=os.environ["target"], grant="both",
            opening=decode((folder / "opening").read_bytes()),
            policy_digest=os.environ["second"], goal="review.required")
row = verify_interval((folder / "current").read_bytes(), (folder / "feed").read_bytes(),
                      Path("examples/policies/v2.pw").read_bytes(), "stamp", **host)
print(canonical(row))
PY
```

Use `interval_decision(feed, policy, **host)` or `intervalDecision(feed, policy, host)` for a local read. To send, use `offer_interval(feed, policy, kind, **host)` or `offerInterval(feed, policy, host, kind)`. The policy and message arguments are bytes. In Node.js supply a Buffer or Uint8Array. The host selects the format. The CLI accepts one standard input marked `-` and emits binary stamps without a trailing newline.

## What crosses the boundary?

| Kind | Purpose | Exact bytes |
| --- | --- | --- |
| `json` | Inspect the conclusion, facts, pins and every fired rule ID | Canonical JSON ordered by key, then LF |
| `program` | Replay the approved rules with interval observations using `premisewire ask` | Policy followed by canonical observer assertions, one line per assertion |
| `stamp` | Confirm agreement with a locally reproducible decision | 32 raw SHA-256 bytes over the ASCII domain `premisewire/interval-decision/1`, one LF and the complete JSON bytes above |

The reader recomputes the answer and checks exact byte equality in every mode. It never evaluates incoming program text. If using the program for a further query, retain the same verified bytes or reissue the program from the same approved snapshot. Reading the file again after checking can pick up another message. Keep snapshots separate. Matching program bytes verify identical inputs and rules. A stamp additionally compares computed decision fields. The stamp is deterministic and carries no sender signature, expiry, confidentiality or replay protection. Anyone with the inputs can recreate it. Authenticate the transport and recheck access immediately before display or action. Repeated checks on the same authorized snapshot can all succeed.

The host must approve the complete interval, including historical observations. With `status`, `receipt` or `none` access the APIs return only `{"action":"deny"}` for read and verify, or no message for send. The CLI exits 1 on denial, 2 on invalid input or mismatch and 0 after successful evaluation or verification. A successful read can still report `unknown`, `refuted` or `conflict`. No result authorizes a merge.

## Rule profile

Supply 1–8192 bytes of canonical ASCII PremiseWire text ending in a single LF. The first two lines declare a session name and exactly one source. The remaining 1–32 lines contain rules. Omit comments, blank lines, events, tabs, leading or trailing spaces and carriage returns. Declaration order is significant to the byte digest. The host chooses an unsigned derived goal.

```text
wire 1 release.review
source observer interval.checked checks.pass checks.steady citation.matches
rule failure review.required <- !checks.steady
rule replacement review.required <- !citation.matches
rule clear !review.required <- checks.steady & citation.matches
```

The [interval reader](review-interval.md) supplies the facts. A missing observation cannot establish a pass. Only an observed failure establishes `!checks.steady`. A later pass can carry a different receipt. An unknown input asserts neither sign. A conflict satisfies neither a positive nor a negative premise. Rules can depend on other rules without cycles. All fired rule IDs appear in sorted order, including fired rules outside the selected goal. See the [comparison](../experiments/policy_exchange/RESULTS.md) before choosing a message format.
