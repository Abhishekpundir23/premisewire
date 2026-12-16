# One clarification across workers and restarts

A reviewer asks for a test verdict. While one assistant is checking, the reviewer corrects the request. They only want to know whether they can still cite the earlier receipt. The first worker can finish its read, but it must withhold the verdict.

[Run a Python and Node.js correction](../examples/turns_demo.py) · [Compare four hosts](../experiments/turns/RESULTS.md) · [Read the message format](clarify.md)

From a checkout with Python 3.11+ and Node.js with `node:sqlite`, run the following offline. The example uses two synthetic captures, two runtimes and a temporary local database. The incoming correction replaces the first turn during an actual callback. The original worker finishes last.

```sh
PYTHONPATH=src python3 -m examples.turns_demo
```

## Try it from the command line

Install the wheel or run `python3 -m pip install .` in a virtual environment. These commands use separate processes for issuing the question, answering it, checking the reply and looking up the outcome. Run them in one Bash session from the checkout.

```sh
set -eu
folder="$(mktemp -d)"
db="$folder/desk.sqlite"
before=examples/rerun/before.json
after=examples/rerun/after.json
fingerprint() {
  python3 -c 'import json,sys; print(json.load(sys.stdin)["fingerprint"])' < "$1"
}
fingerprint "$after" > "$folder/current"
premisewire turns init "$db"
premisewire turns issue "$db" --session desk --turn first --case parcel \
  --baseline "$(fingerprint "$before")" --observed "$(fingerprint "$after")" \
  --anchor status --mode focused --grant both --ttl-seconds 300 > "$folder/question"
premisewire scope reply switch "$folder/question" > "$folder/reply"
premisewire turns finish "$db" "$folder/reply" "$before" "$after" \
  --session desk --turn first --confirmed receipt --observe "$folder/current"
premisewire turns status "$db" --session desk --turn first
```

The worker prints `{"answer":{"receipt_current":false},"outcome":"answered"}`. Status contains `"state":"answered"` and no answer. Running `finish` again reports `already consumed`. The example leaves the temporary folder available for inspection.

Only the question and the canonical reply travel between the host and agent. The host chooses the local file, session, turn, evidence sources, expiry and grant. Obtain `--confirmed` independently from the caller. Never copy the model's proposed choice into it. This fixture uses a static fingerprint file. In live use the trusted observer must keep `--observe` current or supply the word `unavailable`. It is read after checking both captures. Do not use an agent-supplied file.

| Operator action | Effect |
| --- | --- |
| `turns init DB` | Exclusively create a fresh store. Keep the existing file across restarts. |
| `turns issue DB … --ttl-seconds N` | Store a new question with a positive lifetime. The ID must be unique across this file. |
| `turns issue DB … --turn next --replaces first` | In one commit, store a fresh question and close its pending or claimed predecessor in the same case and session. Reauthorize the new grant independently. |
| `turns restrict DB --session desk --turn first --grant receipt` | Narrow the pending grant. Any reduction during a claim closes it as `revoked`, even if the requested field is still allowed. |
| `turns close DB cancelled --session desk --turn first` | Close the question. The other reasons are `skipped` and `unsupported`. |
| `turns status DB --session desk --turn first` | Return state, question, grant, expiry and successor. A status check can record expiry. |
| `turns finish DB REPLY BEFORE AFTER …` | Consume one attempt. Use `-` for the reply on stdin. The host supplies the remaining files. |

Successful commands exit 0. A withheld answer exits 1. A late close or restriction can also exit 1 when a different terminal state has won. Inspect `state` on the returned record. Invalid input, database errors and repeated attempts exit 2 with a diagnostic. Argument errors or a failure reading the reply file can occur before a claim. Check `status` if unsure. Once claimed, even a malformed or oversized reply consumes the turn.

## Integrate a worker

Python owns the lifecycle. Both Python and the [Node.js worker](../integrations/node/README.md#finish-a-shared-clarification) can finish a turn in that same file without reopening the question by hand. Use `TurnStore.create(path)` once, then `TurnStore(path)` on subsequent starts.

```python
import json
import tempfile
import time
from pathlib import Path

from premisewire.clarify import clarification_reply
from premisewire.turns import TurnStore

def capture(name):
    return json.loads(Path(f"examples/rerun/{name}.json").read_bytes())

with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "desk.db"
    desk = TurnStore.create(path)
    key = dict(session="desk", turn="review-1")
    q = desk.issue(
        **key, case_id="parcel", anchor="status", mode="direct",
        baseline=capture("before")["fingerprint"], observed=capture("after")["fingerprint"],
        expires_at=time.time_ns() // 1_000_000 + 60_000, grant="both",
    )
    reply = clarification_reply(q, "receipt")
    desk.restrict(**key, grant="receipt")
    result = TurnStore(path).finish(
        reply, **key, confirmed="receipt",
        load=lambda: (capture("before"), capture("after")),
        latest=lambda: capture("after")["fingerprint"],
    )
    assert result == {"answer": {"receipt_current": False}, "outcome": "answered"}
    assert desk.status(**key)["state"] == "answered"
```

`close` and `restrict` return the resulting state. They cannot reopen a consumed turn. `issue(..., replaces=old_id)` requires a new ID and new confirmation for the new question. A failed replacement leaves the original intact unless it was already expired. Session and turn IDs are lowercase names starting with a letter, with up to 48 ASCII letters, digits, underscores or hyphens. Use opaque references. Never put credentials in names.

## Recover after a failure

1. The host records `pending` before sending the question. If the claim never committed, the same question can still be answered. Check that it remains wanted and authorized.
2. The winning worker commits `claimed` before parsing the reply. Other workers cannot run the evidence callbacks for this ID. A crash can leave `claimed` indefinitely until expiry, cancellation or replacement. A timeout never transfers ownership. If the caller still wants a result, use `replaces` with a fresh turn and obtain a new reply and confirmation.
3. Outside the transaction, the worker checks the [original confirmation, grant and observation](clarify.md#what-the-host-must-do). The worker checks both the loaded observation and a final fingerprint. Read callbacks must be synchronous and read-only.
4. In a second transaction, the worker rechecks its claim, deadline and any intervening stop or restriction. Only a committed `answered` outcome can return fields. A failure after claim normally records `failed`. If the final write also fails, the original claim still prevents a retry. A lost acknowledgement after `answered` does not make the answer retrievable. For a terminal turn, ask a new question with a new ID if needed.

A late reply to a previously closed turn raises an error. A worker already reading when a stop wins returns that stop with a null answer. If the first claim attempt itself discovers expiry it records `expired` and returns a null answer. The deadline is inclusive. Expiry is checked on access using Unix milliseconds, with no background timer. Persisted expiry survives clock rollback. A clock that was wrong before any observation can still delay expiry. Use synchronized trusted clocks. The optional `clock` callback is for testing.

## Boundaries

- This is one trusted SQLite file on one machine. All workers must share its stable path and cooperate through the API. Keep the file private. Authenticate the caller and bind the session and turn outside the wire protocol. The file holds question metadata and terminal state. It stores no reply bodies, evidence captures or answer values. Keep the record to reject reuse. Replacing the file with an older copy or forking a worker mid-read can break these assumptions.
- The grant controls admission at claim. A later stop cannot interrupt a callback or undo access. Enforce any stronger requirement at the evidence source. An in-flight reduction costs an extra confirmation and load if work is still needed. Corrections never widen the predecessor's grant, and the successor requires its own independent authorization.
- The final transaction serializes local policy changes. External evidence can still change after the last observation, including while waiting for the database lock. A committed answer says nothing about delivery or later truth. A [tracked turn](tracked.md) also checks a trusted local publication during that write. No result authorizes a release.
