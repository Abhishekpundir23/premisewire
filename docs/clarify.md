# Ask once before reading release evidence

A reviewer selects the current verdict, then writes “Actually, can I still cite the earlier receipt?” The reviewer has switched questions. Reading both fields would reveal more than requested. A host can offer a single follow-up and require an independent choice before opening any evidence.

The two interfaces express the same four decisions. `status` means the verdict of required checks and `receipt` means whether the original receipt remains current.

| Focused reply | Started with status | Started with receipt |
| --- | --- | --- |
| `keep` | status | receipt |
| `add` | both | both |
| `switch` | receipt | status |
| `clarify` | no read | no read |

The `direct` interface accepts `status`, `receipt`, `both` or `clarify` regardless of the opening field. Use structured choices where possible. The [paired experiment](../experiments/clarify/RESULTS.md) measures the additional interpretation errors that arise from natural-language replies. These APIs accept explicit operations and do not run a language model.

## Host in Python

Run the following from the checkout with PremiseWire installed. For this example the two fingerprints come from trusted local fixtures. In a live system obtain them independently before sending the question, then read current evidence when processing the response.

```python
from pathlib import Path
import json

from premisewire import canonical
from premisewire.clarify import Clarification, clarification_reply

def capture(name):
    return json.loads(Path(f"examples/rerun/{name}.json").read_bytes())

turn = Clarification(
    case_id="parcel", turn="review-42",
    baseline=capture("before")["fingerprint"],
    observed=capture("after")["fingerprint"],
    anchor="status", mode="focused",
)
question = canonical(turn.question)
reply = canonical(clarification_reply(question, "switch"))
result = turn.finish(
    reply, state="active", confirmed="receipt", grant="both",
    load=lambda: (capture("before"), capture("after")),
    latest=lambda: capture("after")["fingerprint"],
)
assert result == {"outcome": "answered", "answer": {"receipt_current": False}}
```

Only `receipt_current` leaves the host. The caller's independent selection is the absolute field `receipt` even though the relative reply is `switch`. The grant is a separate upper bound. A mismatch consumes the turn and produces no answer. Never copy a proposed selection into `confirmed`.

## Reply from the command line

The agent can receive the canonical question on stdin or from a file. This example creates a sample question, then prints the exact bound reply. It needs no captures to process the reply.

```sh
python3 - <<'PY' | premisewire scope reply switch -
from pathlib import Path
import json
from premisewire import canonical
from premisewire.clarify import Clarification

def pin(name):
    return json.loads(Path(f"examples/rerun/{name}.json").read_bytes())["fingerprint"]

host = Clarification(case_id="parcel", turn="review-42", baseline=pin("before"),
                     observed=pin("after"), anchor="status", mode="focused")
print(canonical(host.question))
PY
```

The CLI emits a reply and exits 0 on success. Invalid input exits 2 with a diagnostic on stderr. The sample producer exits without acting on the reply. A real host must keep its original live handle. See the [Node.js walkthrough](../integrations/node/README.md#ask-one-follow-up).

## What the host must do

1. Authenticate the caller and bind a fresh unique turn ID to the session, case, earlier baseline A, observation B at question time, opening field and interface. Send only the question. Keep the live handle and trusted context on the host.
2. Obtain the caller's current independent selection, grant and turn state through trusted controls. A cancellation, replacement, skipped answer or unsupported request must close the turn. Those states take precedence even over an otherwise valid late reply. A natural-language model cannot establish the absence of a cancellation.
3. Call `finish` once. The Python object claims the turn before parsing and rejects competing calls. Node.js closes its handle before inspecting the response. A bad wire message, failed callback, denial or mismatch still consumes the turn. An error means a new question and fresh confirmation are required if the caller still wants to proceed.
4. For an active answer supply synchronous `load` and `latest` functions, even for a grant that might deny the read. The [confirmed read](scope.md) validates A, the loaded later capture and their relationship. To deliver an answer, the later capture, the final observed head and B at question time must all agree. A newer valid capture is withheld even when its verdict is identical.
5. Treat the result as an in-process decision. Keep the authenticated session binding when delivering it. A digest correlates the reply to the exact question. Anyone who knows a question can compute its digest.

**Lifetime limit.** One-use enforcement belongs to the live handle in one process. Reconstructing a handle with the same identifiers, forking a process or handling the same turn on two workers can defeat that guarantee. A multi-worker host needs its own atomic claim and durable record for each turn, including cancellation and restart behavior. The [shared turn store](turns.md) provides that lifecycle for cooperating local workers. Do not reuse turn IDs. An update after the last observation or an unobserved change and reversal can still escape detection.

## Wire and outcomes

A `premisewire/clarify/1` question has exactly `format`, `case`, `turn`, `baseline`, `observed`, `anchor` and `mode`. Case and turn start with a lowercase ASCII letter and allow lowercase ASCII letters, digits, underscores and hyphens, up to 48 characters. Both fingerprints are 64 lowercase hexadecimal digits.

A `premisewire/clarify-reply/1` reply has only `format`, `question` and `choice`. The question field holds SHA-256 of the canonical question, excluding any trailing newline. Each wire message is sorted, compact UTF-8 JSON up to 512 bytes including an optional single LF. Python also accepts dictionaries. JavaScript accepts a plain question object or canonical wire when constructing a reply, and text or a byte array when finishing a turn.

The result contains `outcome` and `answer`. Only `answered` returns selected fields. All other valid outcomes return `null` for the answer.

| Condition, evaluated in order | Outcome | Evidence callbacks |
| --- | --- | --- |
| Trusted state closes the turn | `cancelled`, `unsupported`, `replaced` or `skipped` | None |
| Active reply asks for no read | `clarify` | None |
| Confirmed choice differs | `mismatch` | None |
| Grant covers only part or none of the choice | `denied` | None |
| Final observation missing | `unavailable` | Load and latest |
| Loaded, opening or final observation disagree | `superseded` | Load and latest |
| Valid current answer | `answered` | Load and latest |

Host state is `active` or one of the four closing states. Confirmed choice is always a direct selection. Use `clarify` when closing without a selection. A grant is `none`, `status`, `receipt` or `both`. A closed state ignores the reply, so it can be omitted with `None` or `null`. Invalid host context, malformed active input, invalid evidence and attempts to reuse a handle raise errors. No outcome gives release authority.
