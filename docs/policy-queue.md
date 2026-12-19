# Answer several release questions from one history

A reviewer sees a green build. Between that pass and the next, the tests fail once. A release assistant has four questions. Does someone need to review? Can we approve? Can we reuse the old citation? Should we rerun the tests?

The [example](../experiments/policy_queue/fixtures.py) reports **supported**, **conflict**, **refuted**, **refuted** in that order. The approval rule sees support for both sides. An automatic release based only on the latest pass would skip the disagreement.

## Try the replay

Use Python 3.11+ and Node.js 22+ in a checkout. The output is a standalone page with synthetic examples.

```sh
PYTHONPATH=src python3 -m examples.policy_queue_demo > queue.html
```

Open `queue.html`. Select a permission change at the last check. Even after calculating every answer the receiving agent returns only a denial. [Reproduce the benchmark](../experiments/policy_queue/RESULTS.md) to add measurements.

## Run a handoff

Run the next three blocks in one shell. The first makes an isolated fixture using a synthetic build history and two policy files. In a real service the host must supply trusted policy pins, permissions, reviewer identity and a current history digest independently of the delivery.

```sh
set -eu
export PYTHONPATH=src
export desk="$(mktemp -d)"
python3 - <<'PY'
import os
from pathlib import Path
from experiments.interval.corpus import cases
from experiments.policy_queue.fixtures import request
from premisewire import canonical

folder = Path(os.environ["desk"])
case = next(c for c in cases() if c.block == 1 and c.scenario == "recovered1")
host, files = request(case, 4, 2)
for key, value in [("host", host), ("feed", case.feed)]:
    (folder / key).write_text(canonical(value) + "\n")
for pin, raw in files.items():
    (folder / (pin + ".pw")).write_bytes(raw)
PY
check_release_questions() {
  python3 -m premisewire observer policy-queue "$desk/feed" \
    --authority "$desk/host" --rules "$desk" \
    --case run-7400210 --reviewer release-desk "$@"
}
check_release_questions --stamp > "$desk/stamp"
check_release_questions --verify-stamp "$desk/stamp"
```

The sender writes one raw 32-byte stamp. Without either stamp flag the CLI prints the local checked decision. Verification prints the entire recomputed decision on a match. Exit 0 means success. A withdrawal or a different case or reviewer exits 1 with `{"action":"deny"}`, or empty stdout when sending. Invalid inputs, missing files and mismatches exit 2. Either the feed or incoming stamp can use `-` for standard input. A file redirected from a failed sender can be empty. Check the exit status.

### Verify in Node.js

```sh
node --input-type=module <<'JS'
import { readFileSync } from 'node:fs';
import { verifyQueue } from './integrations/node/interval-policy.mjs';
const read = name => readFileSync(process.env.desk + '/' + name);
function authority() {
  const host = JSON.parse(read('host'));
  return host.case === 'run-7400210' && host.reviewer === 'release-desk'
    ? host : { grant: 'none' };
}
const row = verifyQueue(read('stamp'), authority, () => read('feed'), pin => read(pin + '.pw'));
console.log(JSON.stringify(row));
JS
```

### Verify in Python

```sh
python3 - <<'PY'
import os
from pathlib import Path
from premisewire import canonical
from premisewire.protocol import decode
from premisewire.policy_queue import verify_queue

read = lambda name: (Path(os.environ["desk"]) / name).read_bytes()
def authority():
    host = decode(read("host"))
    if host.get("case") == "run-7400210" and host.get("reviewer") == "release-desk":
        return host
    return {"grant": "none"}

result = verify_queue(read("stamp"), authority, lambda: read("feed"), lambda pin: read(pin + ".pw"))
print(canonical(result))
PY
```

Both APIs take three synchronous callbacks, in order. Supply a fresh authority record, a complete [feed](observer.md) and the approved policy bytes by digest. Use `decide_queue` or `decideQueue` for a local answer and `offer_queue` or `offerQueue` for a stamp. Verification takes the sender's raw bytes first. Python uses bytes and Node uses Uint8Array or Buffer. The CLI reads trusted local files. The examples assume small host-controlled files and canonical JSON with unique keys.

## What the host authorizes

The host authenticates the caller and selects a single reviewer and case before returning a snapshot. A record with `grant` set to `none`, `status` or `receipt` denies the entire request. A full approval has exactly these fields.

| Field | Meaning |
| --- | --- |
| `grant` | `both` authorizes the complete decision, including all three interval facts and **all** fired rule IDs in each policy. Split policies if even one of those names is sensitive. |
| `case`, `reviewer` | Lowercase identifiers matching `[a-z][a-z0-9_-]{0,47}`. Both runtimes use `case` here. |
| `expected`, `opening` | Current feed digest and a trusted passing [opening head](review-interval.md) containing case, revision, fingerprint and digest. |
| `epoch` | Positive integer up to 2⁵³ − 1. The host increments this durably on every authority change, including a temporary revocation followed by restoration. Never reuse an old epoch. |
| `questions` | Ordered list of 1–32 unique objects with `policy` and `goal`. Use up to eight distinct SHA-256 digests in lowercase hex and unsigned atoms derived by the corresponding [policy](interval-policy.md). |

Publish each snapshot atomically. The CLI rereads a host-controlled JSON file up to 16,384 bytes and loads each policy from `<digest>.pw` in a trusted directory. A question list in an agent's message cannot establish any of these permissions. Use a host callback for a live authority service. Callbacks should return stable records during each read, report errors and enforce their own access controls.

## What travels and what can change

1. Read authority before touching evidence. Validate the recorded history once against the opening and current digest. Recheck the entire approval.
2. In first-use order, verify and evaluate each distinct policy once. Recheck authority after each. Every answer includes the policy pin, goal, status and sorted IDs of all fired rules in that file. The result keeps the interval facts, case, digest, opening offset, revision, reviewer and epoch.
3. When sending or verifying, hash the ASCII domain `premisewire/policy-queue/1`, LF, the UTF-8 [canonical JSON](protocol.md) decision and LF using SHA-256. Compare the raw bytes when verifying. Any reordering, epoch change or new digest invalidates the previous stamp.
4. Recheck authority before returning even a mismatch. A different valid snapshot aborts the whole read. A denied sender returns Python `None` or JS `null`. Other denied calls return only the denial object. Malformed inputs or loader errors abort without decisions. Avoid exposing diagnostic details to an untrusted peer.

One clean call with *p* policies reads authority *p + 3* times. No verification result survives the call. This assumes independently available histories, approvals and policies on both sides. The stamp proves agreement given these trusted inputs. It does **not** authenticate the sender, convey the evidence, detect replay under unchanged authority or grant permission to release a build.

The last check is a point in time. An authority change immediately afterwards can still race a disclosure. If an action must be indivisible with permission, the host needs a conditional write or transaction against the current epoch and evidence at the action boundary. Unrecorded changes between reads are invisible. Use a [single decision](interval-policy.md) for an executable handoff or a dedicated application check for a trusted local workflow.
