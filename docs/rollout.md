# Which saved notes need a second review?

The build still passes. QA changes a rule so that a rerun replacing the original job evidence triggers another review. A saved release summary asks two questions. The build still qualifies under the pass rule, but the answer to “Do we need another review?” has changed. Reopen that summary. A note asking only whether to rerun can get a fresh receipt if that answer stayed the same.

## Try the offline replay

From a checkout with Python 3.11+, generate one standalone HTML page.

```sh
PYTHONPATH=src python3 -m examples.rollout_demo > rollout.html
```

Open `rollout.html`. Start with **Release summary** and switch between **Changed only** and **Reopen all**. Change the scenario to see what happens when the evidence advances, permission expires or a source edit preserves all answers. These are deterministic examples. [Compare the controls and timings](../experiments/rollout/RESULTS.md).

## Recheck four notes

This walkthrough uses Python, a POSIX shell and an optional Node.js 22+ reader. It needs no network, model or OPA installation. Keep the shell open for all the commands. First save the synthetic host authorization, current history, previous table receipt and approved [decision tables](decision-table.md) in a temporary directory.

```sh
set -eu
export PYTHONPATH=src
export desk="$(mktemp -d)"
python3 - <<'PY'
import os
from pathlib import Path
from experiments.rollout.scenarios import scenarios
from premisewire import canonical

root = Path(os.environ["desk"])
trial = next(t for t in scenarios() if t.key == "b1-steady1-rule")
for name, record in (("host", trial.host), ("feed", trial.feed)):
    (root / name).write_text(canonical(record) + "\n")
(root / "old.stamp").write_bytes(trial.stamp)
for pin, raw in trial.tables.items():
    (root / (pin + ".pwt")).write_bytes(raw)
PY
```

Generate a report and independently reconstruct it. The CLI prints the complete local report on success, a denial with exit code 1 on insufficient access, and an error with exit code 2 on bad evidence, malformed input or mismatches. Check the exit code before consuming the file. At most one of the feed, stamp and proposed report can use stdin.

```sh
check_release_notes() {
  python3 -m premisewire observer rollout "$desk/feed" --authority "$desk/host" \
    --case run-7400210 --reviewer release-desk --rules "$desk" \
    --prior-stamp "$desk/old.stamp" "$@"
}
check_release_notes > "$desk/report"
check_release_notes --verify-report "$desk/report"
```

The `review` and `release` notes reopen. Each points to one change in `review.required` from `refuted` to `supported`. The `citation` and `recovery` notes receive fresh receipts. A renewal means the recorded answers still match. An unchanged “no”, conflict or unknown can also be renewed. It grants no permission to release anything.

### Use a prepared change index in Python

The default reader compares every selected answer. Repeated workloads may also supply a trusted in-process index for an exact pair of tables. The index lists affected goals for each of the 27 input combinations. Use only host-approved policy bytes when preparing it.

```sh
python3 - <<'PY'
import os
from pathlib import Path
from premisewire import canonical
from premisewire.decision_table import prepare_table
from premisewire.protocol import decode
from premisewire.rollout import prepare_rollout, verify_rollout

root = Path(os.environ["desk"])
def read(name):
    return (root / name).read_bytes()

def authority():
    host = decode(read("host"))
    after = host.get("after", {})
    if after.get("case") == "run-7400210" and after.get("reviewer") == "release-desk":
        return host
    return {"grant": "none"}

approval = authority()
tables = {}
for side in ("before", "after"):
    binding = approval[side]["table"]
    pin = binding["artifact"]
    tables[pin] = prepare_table(read(pin + ".pwt"), binding)
plan = prepare_rollout(*tables.values())
print(canonical(verify_rollout(decode(read("report")), authority, lambda: read("feed"),
                              tables.__getitem__, lambda: read("old.stamp"), plan=plan)))
PY
```

`check_rollout(authority, load_feed, load_table, load_stamp, *, plan=None)` produces the same report. The loader accepts a digest and returns approved raw bytes or a prepared handle. Reuse only verified rule data. The reader still validates the history, checks both approvals and recomputes both decisions. When the three facts differ, it compares all selected answers. A policy diff alone cannot account for a new failure or a changed citation.

### Verify in Node.js

```sh
node --input-type=module <<'JS'
import { readFileSync } from 'node:fs';
import { verifyRollout } from './integrations/node/rollout.mjs';
const read = name => readFileSync(process.env.desk + '/' + name);
function authority() {
  const host = JSON.parse(read('host'));
  return host.after?.case === 'run-7400210' && host.after?.reviewer === 'release-desk'
    ? host : { grant: 'none' };
}
const result = verifyRollout(JSON.parse(read('report')), authority, () => read('feed'),
  pin => read(pin + '.pwt'), () => read('old.stamp'));
console.log(JSON.stringify(result));
JS
```

Node's `checkRollout` takes the same four callbacks as Python. The two readers independently generate the same report. The examples share local files for convenience. In a real handoff, load the proposed report separately from the recipient's own trusted inputs. Enforce bounded messages and unique JSON keys before passing objects to Node. This example uses known local JSON.

## Approval and result

The trusted host supplies five fields. Never derive approval or the list of questions from the report being checked.

| Field | Host responsibility |
| --- | --- |
| `grant` | Require `both` to read the current and historical decisions. A partial or absent permission represented by `status`, `receipt` or `none` withholds the whole report. |
| `before` | Provide the exact [table approval](decision-table.md#file-and-api-details) used for the old receipt, including its original epoch. |
| `after` | Authorize a different table under a strictly higher epoch. Both records must specify full grants, the same authenticated reviewer, case, passing opening and ordered list of goals. |
| `prior_revision` | Identify the number of observations in the earlier history. The prefix of the current feed must match the saved digest at that position. Histories are limited to 256 observations. |
| `notes` | Select 1–64 ordered objects, each with a unique lowercase `id` and an ordered list of 1–32 distinct approved `goals`. Save these selections independently at drafting time. |

Each note is an exact set of questions. A `reopen` row lists only changed goals in the note's order, with before and after statuses. A `renew` row carries an empty change list and a fresh receipt. A changed history sets `evidence_changed` even when all answers match. Include a citation question if the note relies on particular jobs. For prose that names an exact capture, the host must separately enforce that requirement. This reader cannot infer missing dependencies from free text.

Both receivers recompute the old and new [table stamps](decision-table.md#file-and-api-details). They require the saved 32-byte stamp to match the old decision. Each new hash covers the ASCII domain below followed by LF, UTF-8 [canonical JSON](protocol.md) and LF. The digest is lowercase SHA-256 hex. The fields `before` and `after` contain the two table stamps encoded as lowercase hex.

| Output | Domain | JSON fields |
| --- | --- | --- |
| Whole comparison | `premisewire/rollout/1` | `before`, `after`, ordered host `notes` |
| Individual renewal | `premisewire/note-renewal/1` | `before`, `after`, note `id` and ordered `goals` |

The whole comparison binds the selection even if every note reopens. Receivers check every field, including the ordering and each receipt. A renewal can verify a saved note within this report. A subsequent rollout needs a new full table stamp from the approved review. The note receipt cannot substitute for that stamp.

## Withdrawal and interruption

An ordinary successful read takes six snapshots of authority. It checks initially, after loading the feed, after loading each table, after reading the old stamp and immediately before returning. An observed change to valid authority withholds the entire result. Malformed data can raise an error. There are no per-note writes. Retry interrupted computations from the original inputs with live access checks.

The host must serialize the last comparison of the entire approved state and its actual use. The [study](../experiments/rollout/RESULTS.md) simulates this with a single-process lock. A permission change can still arrive after the library returns. Use monotonically increasing epochs even when access is restored, authenticate the caller, protect host files and apply a durable retry policy at the destination. A digest supplies no authentication or guarantee of exactly-once delivery.
