# Which result did QA mean to correct?

QA reports that Linux and Windows passed. Release marks the build ready.
QA then withdraws the Linux report (`qa:1`) after finding an old log and
posts a failure (`qa:4`). A new message arrives.

> I need to correct my revised Linux result.

An agent can propose a target or ask for clarification. PremiseWire
checks whether the selected assertion is still active and belongs to QA.
**Two different answers pass this check.** The Windows result (`qa:2`)
is still active too. Only the person who asked can confirm the intended
change.

## Try the chat offline

From the repository root, run the [synthetic chat](../examples/correction_target_demo.py).
It uses an in-memory [journal](journal.md) and needs no model or network.

```sh
export PYTHONPATH=src
python3 -m examples.correction_target_demo
python3 -m examples.correction_target_demo --proposal qa:2
python3 -m examples.correction_target_demo --clarify
```

The first asks about Linux. The second deliberately picks Windows.

```text
QA says, "I need to correct my revised Linux result."
qa:2 is an active QA assertion.
Reviewer asks, "Did you mean the Windows result?"
Example mismatch. QA meant Linux.
No records changed.
```

That warning uses a hand-labelled answer in the example. The checker
doesn't interpret the message. The third command uses an explicit
`None` (`null` in JavaScript) and asks which result QA meant.

The following cases exit with status 2, leave stdout empty and write
`No verified proposal to display.` to stderr.

| Arguments | Reason |
| --- | --- |
| `--proposal qa:1` | The old Linux assertion was withdrawn. |
| `--proposal qa:3` | This event is the retraction itself. |
| `--proposal release:1` | Another writer owns the assertion. |
| `--scenario renewed` | Permission was renewed between issue and verification. |
| `--scenario withdrawn` | QA withdrew the revised result before verification. |

Both scenarios invalidate the earlier packet even with `--clarify` or
`--proposal qa:2`. A failed check never silently selects a replacement.

## Send a Python proposal to Node.js

Run both blocks in the same shell at the repository root. Python checks
the proposal and verifies the canonical bytes before sending them.

```sh
make_synthetic_proposal() {
  PYTHONPATH=src python3 - <<'PY'
import sys
from examples.correction_target_demo import REQUEST, journal
from premisewire import canonical, check_correction_target, verify_correction_target

current = journal()
def latest():
    return dict(pin=current.pin, writer="qa", generation=1)

args = current, REQUEST, "qa:4"
report = check_correction_target(*args, writer="qa", latest=latest)
packet = canonical(report).encode()
verify_correction_target(packet, *args, writer="qa", latest=latest)
sys.stdout.buffer.write(packet)
PY
}
```

Node.js 22+ reconstructs the same fictional journal independently. It
checks the Python packet against the original proposal and confirms that
its own checker produces identical bytes. Expect `qa:4`.

```sh
make_synthetic_proposal | node --input-type=module -e '
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { Journal } from "./integrations/node/journal.mjs"
import { Writer } from "./integrations/node/writer.mjs"
import { encodeChallenge } from "./integrations/node/challenge.mjs"
import { checkCorrectionTarget, verifyCorrectionTarget } from "./integrations/node/correction-target.mjs"

const sources = { qa: ["linux.pass", "windows.pass"], release: ["ready"] }
const host = { policy: { name: "build", sources, rules: [] }, receiver: "desk" }
const policy = new Journal(host).policyId
const qa = new Writer({ agent: "qa", policy, sources })
const release = new Writer({ agent: "release", policy, sources })
const first = qa.assert("linux.pass", "Linux passed.")
const ids = [
  first,
  qa.assert("windows.pass", "Windows passed."),
  release.assert("ready", "The release is ready."),
  qa.retract(first, "I read the Linux log from the previous build."),
  qa.assert("!linux.pass", "Linux failed on this build.")
]
const events = [...qa.packet().events, ...release.packet().events]
const boundaries = ids.map(id => ({ kind: "commit", events: [id] }))
const current = new Journal({ ...host, events, boundaries })
const latest = () => ({ pin: current.pin, writer: "qa", generation: 1 })
const args = [current, "I need to correct my revised Linux result.", "qa:4", "qa", latest]
const packet = readFileSync(0)
const checked = verifyCorrectionTarget(packet, ...args)
assert.deepEqual(packet, Buffer.from(encodeChallenge(checkCorrectionTarget(...args))))
console.log(checked.target)
'
```

## Host responsibilities

- Retain the exact request, proposed ID or explicit clarification, and
  authenticated writer independently of the packet. The request follows
  the evidence text rules, with 1–512 Unicode code points. The ID must
  name an active assertion from that writer, including its canonical
  sequence number.
- Replace the synthetic `latest` with a trusted synchronous lookup.
  Return exactly `pin`, `writer` and an integer `generation` from 1 to
  2,147,483,647, or return `None`/`null` on revocation. Read the current
  permission each time. Change the generation on renewal and never reuse
  a grant generation. Both checking and verification sample before and
  after inspecting the journal.
- Keep the packet private. It is canonical UTF-8 JSON, at most 512 bytes,
  with no trailing newline. It contains `format` set to
  `premisewire/correction-target/1`, `target` set to the proposed ID or
  `null`, and `context` set to the lowercase SHA-256 hex digest of the
  canonical JSON array `[pin, writer, generation, request]`. The digest
  omits raw text from the packet. It provides no sender authentication or
  protection against guessing a short request.
- Verify again with current inputs before display. On Python `WireError`
  or a JavaScript exception, withhold the result. Even a verified ID
  grants no permission to read evidence, retract a claim or write a
  replacement. Confirm intent and check permissions again before acting.
