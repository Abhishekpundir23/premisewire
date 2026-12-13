# Recheck a late reply

A release assistant proposed that the tests passed and the old citation was current. The first reply arrived after another job finished. Check the same proposal against the latest evidence without asking the assistant to start over.

From a checkout, run the following command and open `refresh.html`.

```sh
PYTHONPATH=src python3 -m examples.refresh_demo > refresh.html
```

In **The last check passes**, the verdict changes from unknown to supported. The citation is still stale. Switch to **Another clean run**. The verdict stays supported while the old citation expires. The demo replays precomputed synthetic histories, including the evidence that an observer would normally keep separate.

## What each party keeps

| Observation | Role |
| --- | --- |
| A | Original capture and receipt, held by all parties |
| B | Capture behind the late [challenge](challenge.md). The receiver kept the request, reply, original claim, case and independently supplied seal |
| C | Successor the receiver wants to check. An observer supplies the renewal seal and two observations of the current fingerprint |
| D | Optional further observation that can arrive during verification |

The observer and sender each validate A, B and C, including the transition from B to C. Only the observer supplies trusted inputs. The receiving agent needs neither the B nor C snapshot. It verifies the original exchange as historical evidence, reconstructs a complete A → C challenge, and checks it as if the sender had started over. **Both answers concern the original A receipt.** Replacing A with B changes the question.

The observer must authenticate the source, enforce capture order and independently deliver seals and current fingerprints. A hash anyone can compute cannot do that work. The sender needs the original request for a refresh. Keep it with the exchange or count the cost of resending it. Protect job evidence, claims and caches as you would protect the original reports.

## Run the exchange

Install the [CLI](../README.md#run-it-in-a-minute). This walkthrough simulates all parties on one machine. Prepare a synthetic sequence where a successful Build row first appears at B, then Tests finishes with a cancellation at C.

```sh
work=$(mktemp -d)
python3 - "$work" <<'PY'
import json, sys
from pathlib import Path
from premisewire.pilot_demo import demo_plan

root = Path(sys.argv[1])
cases = {case["id"]: case for case in demo_plan()["cases"]}
first, second = cases["run-06-1"], cases["run-06-2"]
for name, capture in [("a", first["before"]), ("b", first["after"]), ("c", second["after"])]:
    (root / (name + ".json")).write_text(json.dumps(capture))
(root / "head").write_text(second["after"]["fingerprint"] + "\n")
PY
a="$work/a.json"
b="$work/b.json"
c="$work/c.json"
```

First make the original proposal and keep its evidence. The independent observer can compute both seals from the case and field names without knowing the proposed values. Pass `--field status` or `--field receipt_current` to both seal commands when checking just one field.

```sh
original=$(premisewire challenge seal "$a" "$b" --case parcel)
premisewire challenge plan "$a" "$b" --case parcel --status supported --receipt current \
  --binary > "$work/request.pwq"
premisewire challenge answer "$a" "$b" "$work/request.pwq" > "$work/reply.json"
renewal=$(premisewire challenge renewal "$a" "$b" "$c" --case parcel)
premisewire challenge refresh "$a" "$b" "$c" "$work/request.pwq" \
  --binary > "$work/update.pwr"
```

The receiver can now check the refresh without opening B or C. It expects exit 1 for a corrected proposal.

```sh
premisewire challenge recheck "$a" "$work/request.pwq" "$work/reply.json" "$work/update.pwr" \
  --case parcel --status supported --receipt current --expect "$original" \
  --renewal "$renewal" --observe "$work/head" || test "$?" -eq 1
```

The answer is `unknown` and `receipt_current` is false. The cancellation does not establish a failure. The verdict and citation already had those values at B, so `changed_fields` is empty. Both differ from the proposal, so `differences` contains both names. The returned `reused` list contains index 0 for Build.

### Use the result

| Outcome | CLI exit | What the caller can use |
| --- | ---: | --- |
| `agree` | 0 | The requested fields are correct for C. A changed field can now agree with the proposal |
| `correct` | 1 | Use the checked `answer` for the requested fields. Inspect `differences` for mistakes in the proposal |
| `superseded` | 1 | At least one available observation differed from C and neither was missing. Obtain a new proof |
| `unavailable` | 1 | One or both observations were unavailable. Wait for a trusted source |
| Invalid input or read error | 2 | No result on stdout. Correct the inputs or resolve the error |

For a current result, `changed_fields` compares the checked answers at B and C. A review queue that only needs to flag changed answers can use this field. An audit queue may require review even if the answer stayed the same. Always record the fresh evidence for the new observation. `exchange` is the reconstructed A → C request and reply. A receiver can keep that verified exchange and its now checked request seal for the next refresh, continuing to use A. Never import an unchecked message's seal as a trusted input.

For either withheld result the answer and exchange are null and all three lists are empty. Never interpret those empty lists as evidence that nothing changed. Even `agree` can mean the checks failed. No result grants permission to release.

### Observe the head twice

`--observe FILE` opens a trusted local file before checking the messages and reopens it after verifying them. Use a host-controlled location and replace the file atomically. Its entire content must be the lowercase 64-digit fingerprint or the word `unavailable`, optionally followed by one LF. A missing file is a read error. The operator can explicitly select `--unavailable` during a known outage. For offline replay, use `--opened FIRST --latest LAST` with two recorded observations.

The verifier compares both observations with the target fingerprint. Two equal readings cannot reveal an intervening change that reverted, a stale source, or a change after the last read. Use an ordered authority and a separate check at the point of action where those risks matter.

## Use Python

The example simulates a synchronous last read with a callback. In a service, obtain `opened` immediately before checking and pass the actual observer function as `latest`. Return `None` for a known outage. Unexpected reader errors propagate to the caller.

```python
from premisewire.challenge import answer_challenge, challenge_seal, plan_challenge
from premisewire.pilot_demo import demo_plan
from premisewire.refresh import (
    pack_refresh, refresh_challenge, refresh_seal, unpack_refresh, verify_refresh,
)

cases = {case["id"]: case for case in demo_plan()["cases"]}
first, second = cases["run-01-1"], cases["run-01-2"]
a, b, c = first["before"], first["after"], second["after"]
case_id = "run-01-1"
claim = {"status": "unknown", "receipt_current": True}
pin = challenge_seal(a, b, case_id=case_id)
renewal = refresh_seal(a, b, c, case_id=case_id)
question = plan_challenge(a, b, case_id=case_id, claim=claim)
reply = answer_challenge(a, b, question)
wire = pack_refresh(refresh_challenge(a, b, c, question))
head = c["fingerprint"]

result = verify_refresh(
    a, question, reply, unpack_refresh(wire), case_id=case_id, claim=claim,
    expected=pin, renewal=renewal, opened=head, latest=lambda: head,
)
assert result["changed_fields"] == ["status"]
assert result["differences"] == ["receipt_current"]
assert result["answer"] == {"status": "unknown", "receipt_current": False}
```

[Run the Node.js receiver](../integrations/node/README.md#recheck-a-late-reply) · [Read the protocol](refresh-wire.md) · [Compare costs and routing](refresh-results.md)
