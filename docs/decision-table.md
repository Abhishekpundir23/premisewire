# Share a release policy without a second rule file to maintain

A team changes its Rego policy. Now a reviewer must reopen a note if the cited jobs changed, even when every build passed. A second assistant in Node.js needs to check the decision. It can read a **429-byte decision table** generated from the approved source. The table covers all 27 possible combinations of three release facts, including unknown values.

## Try a rerun

Run this from a checkout with Python 3.11+ and open `table.html`. The standalone replay uses deterministic examples and works offline.

```sh
PYTHONPATH=src python3 -m examples.table_demo > table.html
```

Choose yes for current and continuous, then no for citation. Only the need for review changes. Try yes for all three. Both policies now agree, but a receipt issued under the first revision still fails under the second. [Repeat the measurements with OPA](../experiments/tables/RESULTS.md).

## Build, check and compare

Use the same shell throughout on macOS or Linux. [Prepare OPA](../integrations/opa/README.md#reproduce-locally) and set `opa` to its absolute path. The final example also uses Node.js 22+. These four SHA-256 digests belong to the reviewed example files. For a real release, obtain expected source and artifact digests independently of the sender. The example artifact digests were derived from a separate [application model](../experiments/contracts/scenarios.py).

```sh
set -eu
export PYTHONPATH=src
export opa
export desk="$(mktemp -d)"
one=50d58567f8d178db003dd5c88088c29323d20334dc95107205ffcb5b720260b4
two=63c1ef945c1cb9abae8719160ebe7cf6db9ef676c0f0d6084c2a43e89e8a0972
export rego=8761a533c507906d7fb5ce4fda03f93dad5bda54463be5ad5c8a6a4aac3ac23b

check_release_table() {
  python3 -m integrations.opa.compile_table "$opa" --rego "$1" --rego-pin "$2" \
    > "$desk/$3.pwt"
  python3 -m integrations.opa.compile_table "$opa" --rego "$1" --rego-pin "$2" \
    --check "$desk/$3.pwt" --table-pin "$3" > "$desk/$4.check"
  python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["table"]))' \
    < "$desk/$4.check" > "$desk/$4"
}
check_release_table integrations/opa/release.rego \
  8e13d719496419bf72dcf9a2cd05e81b5c4d2a42d947df9f43011ab21e169188 "$one" v1
check_release_table integrations/opa/release_v2.rego "$rego" "$two" v2

python3 -m premisewire table-diff "$desk/$one.pwt" "$desk/$two.pwt" \
  --before-approval "$desk/v1" --after-approval "$desk/v2"
```

Compilation checks the source digest and evaluates each input twice, first in forward order and then in reverse. The check command validates the supplied bytes and their expected digest, builds again and requires exact equality. A match exits 0 and prints the binding in `table`. A structurally valid, pinned table with different decisions exits 1 without a binding. Invalid input, evaluator errors or observed instability exit 2. Discard all output files on failure.

The diff contains nine changed rows and nine changed answers for `review.required`. Each group covers three values of `current`.

| Continuous pass | Same citation | Before | After |
| --- | --- | --- | --- |
| yes | no | refuted | supported |
| yes | unknown | refuted | unknown |
| unknown | no | unknown | supported |

`compare_tables` requires the same ordered goals. It groups each transition separately, taking the largest fully covered patterns first in a stable order. Every changed answer appears once. Smaller descriptions may exist. Some combinations may never arise in a real history. A diff grants no permission and renews no receipt.

## Exchange a receipt

Use a synthetic history and a local host record. Each side in a deployment needs its own trusted copy of the evidence and access to current approval. The CLI looks for `<artifact digest>.pwt` in the host's rules directory.

```sh
python3 - <<'PY'
import os
from pathlib import Path
from experiments.interval.corpus import cases
from premisewire import canonical
from premisewire.protocol import decode

folder = Path(os.environ["desk"])
table = decode((folder / "v2").read_bytes())
case = next(c for c in cases() if c.block == 1 and c.scenario == "steady1")
host = dict(case=case.feed["case"], expected=case.feed["digest"], opening=case.opening,
            grant="both", reviewer="release-desk", epoch=2, table=table)
for name, value in [("host", host), ("feed", case.feed)]:
    (folder / name).write_text(canonical(value) + "\n")
PY
check_table_release() {
  python3 -m premisewire observer table "$desk/feed" --authority "$desk/host" \
    --reviewer release-desk --case run-7400210 --rules "$desk" "$@"
}
check_table_release --stamp > "$desk/receipt"
```

The CLI follows the [queue exit codes](policy-queue.md#run-a-handoff). Omit the stamp flag for a local decision. Denied senders exit 1 with empty stdout. The following Python service verifies the receipt against only the source, then replies for verification with only the table.

```sh
python3 - <<'PY'
import os
from pathlib import Path
from integrations.opa.adapter import LocalOPA
from premisewire import canonical
from premisewire.protocol import decode
from premisewire.decision_table import offer_table, verify_table

folder = Path(os.environ["desk"])
def authority():
    record = decode((folder / "host").read_bytes())
    if record.get("case") == "run-7400210" and record.get("reviewer") == "release-desk":
        return record
    return {"grant": "none"}

files = {os.environ["rego"]: Path("integrations/opa/release_v2.rego")}
def policy(pin):
    return files[pin].read_bytes()

inputs = (authority, lambda: (folder / "feed").read_bytes(), policy)
evaluate = LocalOPA(Path(os.environ["opa"]))
decision = verify_table((folder / "receipt").read_bytes(), *inputs, rego=evaluate)
print(canonical(decision))
reply = offer_table(*inputs, rego=evaluate)
if reply is not None:
    (folder / "from-rego").write_bytes(reply)
PY
check_table_release --verify-stamp "$desk/from-rego"
```

The example policy reports both a passing release and a need for review. Citation reuse and a rerun are refuted. Each goal is independent. The example makes no deployment decision.

### Verify the same reply with Node.js

```sh
node --input-type=module <<'JS'
import { readFileSync } from 'node:fs';
import { prepareTable, verifyTable } from './integrations/node/interval-policy.mjs';
const read = name => readFileSync(process.env.desk + '/' + name);
function authority() {
  const host = JSON.parse(read('host'));
  return host.case === 'run-7400210' && host.reviewer === 'release-desk'
    ? host : { grant: 'none' };
}
const binding = authority().table;
const handle = prepareTable(read(binding.artifact + '.pwt'), binding);
const tables = new Map([[binding.artifact, handle]]);
console.log(JSON.stringify(verifyTable(read('from-rego'), authority,
  () => read('feed'), pin => tables.get(pin))));
JS
```

## File and API details

* The format is ASCII, at most 4,096 bytes, single spaces and LF after every line. The four headers are `pwtable 1`, `rego <lowercase SHA-256>`, `facts current continuous citation` and `goals review.required release.approved citation.reusable rerun.required` for these examples.
* The next 27 rows enumerate yes, no and unknown (`Y N U`) in that order, citation varying fastest. The second line of decisions changes from `YYN RSRR` to `YYN SSRR`. Each character in the answer column is supported, refuted, conflict or unknown (`S R C U`) in goal order. Duplicate, missing or misplaced rows and extra columns fail validation.
* The binding contains exactly `artifact`, `rego` and `goals`. The general reader allows 1–32 distinct unsigned goals. The supplied OPA adapter expects the four listed above. The host record uses `table` in place of the [review contract](review-contract.md). It must bind the authenticated reviewer and case to the approved files, current permission epoch, opening checkpoint and expected feed digest.
* Python exposes `prepare_table`, `decide_table`, `offer_table` and `verify_table` in `premisewire.decision_table`. Node exposes `prepareTable`, `decideTable`, `offerTable` and `verifyTable`. Persist the approved bytes. Recreate handles inside a trusted process. Calling `handle.evaluate(facts)` performs a local lookup with exactly the declared three facts and bypasses all review checks.
* Each successful review checks authority before loading evidence, after checking the interval, after loading the pinned policy, after evaluation and before returning. Only rule data can be reused. An observed authority change withholds the answer. A mismatch fails verification.
* A receipt is the raw 32-byte SHA-256 digest of `premisewire/decision-table/1`, LF, UTF-8 [canonical JSON](protocol.md) and LF. The record covers every [interval field](review-interval.md), reviewer, epoch, opening, full table binding and ordered `answers` containing `goal` and `status`. Even an edit to source whitespace requires a new approval and receipt.

## Operating limits

Use trusted self-contained policies and a trusted local executable. The [adapter](../integrations/opa/adapter.py) provides no sandbox. Two passes can detect some instability. Neither compilation nor validation can tell whether a policy silently reads a clock, an undeclared field or other external data. Review those dependencies separately. Adding a fourth fact requires a new format and new coverage tests.

Keep host files private, replace them atomically and enforce unique keys. A receipt establishes local agreement for that decision. It supplies no sender authentication or replay protection. Authenticate the route, handle retries and check the entire authorization snapshot at the moment of use in the same serialized operation as any disclosure or action. A withdrawal after the last check can still race the caller.
