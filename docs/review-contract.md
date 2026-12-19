# Keep an existing Rego policy during a Wire rollout

A release team uses PremiseWire. QA already maintains a Rego rule in Open Policy Agent (OPA). Both receive the same build history. They want to compare decisions without handing over executable code or asking either service to install the other team's engine.

A **review contract** lists the two independently approved policy digests and the goals in order. Each service evaluates its own approved file. A 32-byte receipt binds the common evidence, exact contract, reviewer, permission revision and ordered conclusions. Local rule names stay inside each service.

## Try the failure first

From a checkout with Python 3.11+, generate a standalone replay with no OPA installation.

```sh
PYTHONPATH=src python3 -m examples.contract_demo > contract.html
```

Open `contract.html` and select **Mixed rollout**. A rerun still passes but the job evidence changed. The older rule and the newer rule disagree on whether to review. This default replay uses a table in place of OPA. [Repeat the study with real Rego](../experiments/contracts/RESULTS.md) for measurements.

## Check a proposed pair before rollout

The rest of this guide uses a trusted OPA v1 executable on macOS or Linux, Node.js 22+ and the same shell throughout. [Prepare OPA](../integrations/opa/README.md#reproduce-locally) and set `opa` to its absolute path. The expected SHA-256 digests below belong to the reviewed example files. In deployment, get the expected values from an independent approval process.

```sh
set -eu
export PYTHONPATH=src
export opa
export desk="$(mktemp -d)"
export wire=1298988fb37f3448098047ddaa9824d79593ff8a6027614c6e2f3712db1e6803
export rego=8761a533c507906d7fb5ce4fda03f93dad5bda54463be5ad5c8a6a4aac3ac23b
check_release_pair() {
  python3 -m integrations.opa.preflight "$opa" --wire "$1" --wire-pin "$2" \
    --rego integrations/opa/release_v2.rego --rego-pin "$rego"
}
check_release_pair examples/policies/release_v2.pw "$wire" > "$desk/pair"
cat "$desk/pair"
check_release_pair examples/policies/release_v1.pw \
  7176b13d690f005d2b2b96ae18ca05fd51e9b94ed9e66b970a3328494ea144e2 || test "$?" = 1
```

The first call exits 0 and emits a candidate contract. The second exits 1 and lists the first counterexample and the count of differing inputs. The first difference is `review.required` when `current=yes`, `continuous=yes`, `citation=no`. Invalid inputs or evaluator failures exit 2. A mismatched or invalid pair produces no contract.

The preflight runs all 27 assignments of yes, no and unknown to three facts. It checks four release goals, including on synthetic combinations that may be unreachable. For deterministic pure policies whose only inputs are those three facts, this exercises the complete input table for those goals. It cannot establish agreement for policies that read other data, call external services, depend on time or change between evaluations. A host still has to approve the pair.

## Send from Wire and verify with OPA

This example trusts the matched pair from the controlled preflight and the included synthetic history. Both readers have independent access to authenticated host inputs in an actual deployment. Only the raw stamp needs to pass between them.

```sh
python3 - <<'PY'
import os
from pathlib import Path
from experiments.interval.corpus import cases
from premisewire import canonical
from premisewire.protocol import decode

folder = Path(os.environ["desk"])
pair = decode((folder / "pair").read_bytes())["contract"]
case = next(c for c in cases() if c.block == 1 and c.scenario == "steady1")
host = dict(case=case.feed["case"], expected=case.feed["digest"], opening=case.opening,
            grant="both", reviewer="release-desk", epoch=2, contract=pair)
for name, value in [("host", host), ("feed", case.feed)]:
    (folder / name).write_text(canonical(value) + "\n")
PY
cp examples/policies/release_v2.pw "$desk/$wire.pw"
check_wire_release() {
  python3 -m premisewire observer contract "$desk/feed" --authority "$desk/host" \
    --reviewer release-desk --case run-7400210 --rules "$desk" "$@"
}
check_wire_release --stamp > "$desk/from-wire"
```

The CLI uses the Wire engine. It accepts the same input files, options and [exit codes as a policy queue](policy-queue.md#run-a-handoff). Omit the stamp flags for a local decision. On denial a sender exits 1 with empty stdout. Check exit codes before passing files onward.

```sh
python3 - <<'PY'
import os
from pathlib import Path
from integrations.opa.adapter import LocalOPA
from premisewire import canonical
from premisewire.protocol import decode
from premisewire.review_contract import offer_contract, verify_contract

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
decision = verify_contract((folder / "from-wire").read_bytes(), *inputs, rego=evaluate)
print(canonical(decision))
reply = offer_contract(*inputs, rego=evaluate)
if reply is not None:
    (folder / "from-rego").write_bytes(reply)
PY
check_wire_release --verify-stamp "$desk/from-rego"
```

Both calls print the same four statuses. Review is supported, approval is supported under the example's independent pass rule, citation reuse is refuted and a rerun is refuted. None of these example rules authorizes a deployment.

### Check the reverse delivery in Node.js

```sh
node --input-type=module <<'JS'
import { readFileSync } from 'node:fs';
import { verifyContract } from './integrations/node/interval-policy.mjs';
const read = name => readFileSync(process.env.desk + '/' + name);
function authority() {
  const host = JSON.parse(read('host'));
  return host.case === 'run-7400210' && host.reviewer === 'release-desk'
    ? host : { grant: 'none' };
}
console.log(JSON.stringify(verifyContract(read('from-rego'), authority,
  () => read('feed'), pin => read(pin + '.pw'))));
JS
```

## Implementation contract

* Start from the [queue authority](policy-queue.md#what-the-host-authorizes). Replace `questions` with `contract`, exactly `{wire, rego, goals}`. Both policy pins are required lowercase SHA-256 hex. Use 1–32 distinct unsigned goal atoms in order. The host authorizes all three facts and the whole answer set. Authenticate the caller independently and increment the durable epoch on every approval change, including restoration.
* Use `decide_contract`, `offer_contract` or `verify_contract` in Python, or `decideContract`, `offerContract` or `verifyContract` in Node. Pass callbacks for fresh authority, feed and policy by digest. Verification takes the proposed bytes first. The default engine is Wire. To select Rego, supply Python keyword `rego=` or the last positional callback in Node.
* Each side loads only its own policy. The Wire reader accepts canonical [observer rules](interval-policy.md) up to 8,192 bytes. The Rego callback receives at most 65,536 approved bytes and a fresh record with only `current`, `continuous` and `citation`. It must return exactly one status per selected goal. Valid values are `supported`, `refuted`, `conflict` and `unknown`. Callbacks are synchronous. The optional [local OPA adapter](../integrations/opa/adapter.py) expects the four fixed release goals from `data.release.decisions`, a one-row result for a one-row input array.
* Each successful endpoint reads authority five times, before evidence, after verifying the interval, after checking local policy bytes, after evaluation and before returning. An observed valid change yields only a denial. Senders return Python `None` or JS `null`. Malformed inputs, evaluator failures and mismatched receipts raise errors without partial decisions.
* Both sides hash the ASCII domain `premisewire/review-contract/1`, LF, UTF-8 [canonical JSON](protocol.md) and LF with SHA-256. The decision contains every [interval field](review-interval.md), the exact opening head, reviewer, epoch, contract and ordered `answers` with only `goal` and `status`. This format is separate from queue and individual policy stamps.

## Operating limits

Keep authority and files under host control. Use stable, small records with unique JSON keys and publish updates atomically. The examples use synthetic local files. The adapter starts a trusted local OPA process with an empty environment, a temporary working directory, a five-second execution deadline and a 4 KiB output limit. It provides **no policy sandbox**. Only use reviewed, self-contained rules and a trusted executable. A pin establishes byte identity. It cannot make a program safe to run.

A matching stamp establishes agreement on this decision given the host's inputs. It cannot prove who generated it, which engine they ran or whether the same stamp has already been used. Independently authenticate the route and handle retries. A withdrawal after the final read can still race disclosure. At the moment of use the host must compare the complete approved snapshot and perform its own action within one serialized operation. The [experiment](../experiments/contracts/RESULTS.md) demonstrates that requirement with a single-process lock.
