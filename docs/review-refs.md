# Send a report by reference

A release assistant has two blanks to fill for Mira. She saw a failed build. What came next? Does the original receipt still match at the event she missed? A separate drafting agent can place the answers without seeing either value. The receiving host supplies the facts only after it checks the draft against the current queue.

## Run the handoff

Run from the project root in a POSIX shell. The example sets up a disposable synthetic desk. The host owns the files and both selections. Here both hosts share the same checked desk.

```sh
d="$(mktemp -d)"
export PYTHONPATH=src
python3 -m examples.review_tool_demo --write-case "$d"
echo '[{"id":"brief","field":"status"},{"id":"audit","field":"receipt_current"}]' > "$d/slots.json"
read_review() {
  operation="$1"
  shift
  python3 -m premisewire observer "$operation" "$d/feed.json" \
    --database "$d/desk.db" --case reviewtool --reviewer mira \
    --expected "$(cat "$d/expected.txt")" --pending "$d/pending.json" \
    --packets "$d/packets.json" --slots "$d/slots.json" "$@"
}
read_review refs > "$d/draft.json"
read_review resolve-refs --draft "$d/draft.json"
```

The first command writes two references. Only the contents of `draft.json` belong in the drafting step. The last command prints these two cells in the receiver's order.

```json
[{"after":"supported","field":"status","id":"brief","now":"unverified","revision":3},{"after":false,"field":"receipt_current","id":"audit","now":"unverified","revision":2}]
```

Mira missed the recovery on Brief. The original receipt for Audit expired at revision 2. Neither observation says whether the build is passing now. Reversing the two references without changing the host's selection returns exit 2 and no cells. The command never confirms a display. Confirm only what reached the user through the [review desk](review-desk.md).

## Choose the smallest workflow

- For a fixed layout, `read_review values` fills the report with no draft, model or reference traffic.
- For a draft that crosses a process or waits for review, issue references. Each sender and receiver must have access to the same trusted case, publication digest, reviewer, pending tickets and cause packets. Only the trusted host sees those inputs. Refer to [review preparation](review-tool.md) for the file contract.
- For a writer that can exit before delivery, [save a menu selection](review-checkpoint.md) in a private POSIX directory and retain its digest separately.
- For model output that adds JSON spacing, use `read_review resolve-refs --draft "$d/draft.json" --model-json`. This optional adapter accepts spaces, tabs, CR and LF between JSON tokens. It rejects escape spellings, changes inside a token, extra keys, fences, trailing prose and reordered cells. It cannot infer which errors the model meant to correct.
- For a free-form sentence use the [checked report](review-report.md). The reference resolver verifies an ordered list of cells. It says nothing about surrounding text, column labels, negation or the meaning of a message the drafter attaches. Keep rendering and the choice of recipients with the host.

## Embed in a host

This runnable Python example issues the fields separately, then combines them for the delivery check. The two files of references can travel through separate workers with access to the same review queue. In a real application, take the receiving selection from trusted configuration.

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _write_case
from premisewire import canonical
from premisewire.review_draft import resolve_model_refs
from premisewire.review_refs import resolve_review_refs, review_refs, review_values

with TemporaryDirectory() as folder:
    host, _ = _write_case(Path(folder), "mira")
    brief = {"id": "brief", "field": "status"}
    audit = {"id": "audit", "field": "receipt_current"}
    offered = review_refs([brief], **host) + review_refs([audit], **host)
    slots = [brief, audit]
    values = resolve_review_refs(canonical(offered), slots, **host)
    assert values == review_values(slots, **host)
    assert values[1]["after"] is False
    assert resolve_model_refs(json.dumps(offered, indent=2), slots, **host) == values
```

[Native Node.js example](../integrations/node/README.md#pass-a-review-by-reference) uses the same file inputs and reference bytes. For spaced model output import `resolveModelRefs` from `integrations/node/review-draft.mjs` and pass the same three arguments as `resolveReviewRefs`. Withhold the whole report on failure. Refresh host state before asking for a new draft. Keep diagnostics private.

## Reference format v1

The host chooses an ordered list of 1–512 distinct `{id,field}` slots from one queue of 1–256 notes. A note may contribute both `status` and `receipt_current` if both changed at its first relevant event. The lookup cannot skip to a later event. The pending file is a canonical array of `{id,reviewer,ticket}` records in packet order, with at most one final LF. A held or unchanged slot has no reference.

Let `H` be SHA-256 of canonical UTF-8 JSON using the [wire conventions](protocol.md). Compute `context` as lowercase hex of `H(["premisewire/review-queue/1",caseId,expected,reviewer,pending,packets])`. Use the ordered pending list with its private tickets and the freshly verified packet array. For each [destination](review-direction.md) compute `H(["premisewire/review-ref/1",context,destination])`. Encode the digest bytes in unpadded base64url and prefix `r1.`. The resulting 46-character reference is independent of its position in a report. That permits composition within a queue. Even one changed neighboring ticket changes the binding.

The draft is a compact canonical JSON array of these strings in the receiving host's chosen order, up to 32,768 bytes with at most one optional final LF. On each read the host checks the publication and tickets before and after verifying evidence. The resolver regenerates the expected references and compares the entire array. A request containing a token cannot choose a note or field. Missing, extra, duplicate, foreign, stale or misplaced references yield no cells.

## Boundaries

A reference can be linked to an earlier appearance while its queue is unchanged. It grants no permission, proves no identity and supplies no encryption. It is reusable for reads while the same tickets remain pending. Keep raw tokens out of logs when possible. Access changes must reach the host. A delayed display needs a new check. The system cannot detect an update the source never published or guarantee that evidence remains unchanged after a read. It supplies neither a current verdict nor release authorization.

[Compare 19 handoffs](../experiments/review_refs/RESULTS.md) · [See model formatting failures](../experiments/ref_copy/RESULTS.md)
