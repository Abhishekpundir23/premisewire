# Settle a disagreement with selected job evidence

An agent says the checks passed. Another thinks the old receipt is still current. They may be wrong for different reasons. A single failure refutes the verdict. A change of attempt expires the citation even if every job passed again. The evidence request names only the fields under discussion.

Try the offline example from a checkout. Open `challenge.html`, switch **Two tests fail** to **Another clean run**, then select **Newer capture**. Watch the observations, message sizes and decision change.

```sh
PYTHONPATH=src python3 -m examples.challenge_demo > challenge.html
```

The page contains synthetic captures and precomputed outcomes for exploration. It includes the observer's full inputs. Give an actual recipient only the messages intended for it.

## Who has to know what?

| Role | Required inputs | Output |
| --- | --- | --- |
| Trusted observer | Both validated [captures](reruns.md), case ID and disputed field names | A seal for the pair and field set. Separately, the latest capture fingerprint when asked |
| Planner | Both captures, case ID and proposed field values | A request for specific job indices |
| Evidence holder | Both captures and the request | A reply with selected job observations |
| Receiving agent | Earlier capture, its own case ID and proposal, trusted seal, latest fingerprint, request and reply | Checked fields or a reason to withhold them |

The observer, planner and evidence holder can be parts of one service. **The planner reads the later capture.** A receiver with only an earlier snapshot cannot choose the minimum rows on its own. The service can precompute three seals per pair, one for each field selection. It can do this before seeing any proposal.

Obtain the seal and the latest fingerprint through a trusted channel independent of the received messages. The seal commits to the case, prior receipt, exact capture pair, field set, change mask, selection and observations. It is a hash anyone can compute. It cannot authenticate a sender or prove that the observer saw the newest data. If the recipient cannot trust the change mask or requires a full audit, use [complete replay](reruns.md#verify-a-handoff).

Protect both captures and restrict who can request each field. A request contains the disputed values. A reply can reveal job identifiers, results, the attempt number and which other jobs changed. Independently chosen queries can expose more evidence in combination. The library enforces message consistency. The host handles access, delivery, authenticated pins and retention.

## Run an exchange from the terminal

Install the [CLI](../README.md#run-it-in-a-minute). These commands use both sides of a fictional exchange in one checkout. The observer pins the proof and checks the current capture. In the demo, Package went missing on a partial rerun.

```sh
work=$(mktemp -d)
before=examples/rerun/before.json
after=examples/rerun/after.json
seal=$(premisewire challenge seal "$before" "$after" --case parcel)
latest=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["fingerprint"])' < "$after")
echo "$work"
```

The planner receives the proposal Supported and Still current. The evidence holder checks the request against both captures before sending any rows.

```sh
premisewire challenge plan "$before" "$after" --case parcel \
  --status supported --receipt current > "$work/request.json"
premisewire challenge answer "$before" "$after" "$work/request.json" > "$work/reply.json"
```

On the receiving side, only the earlier file is needed alongside the two messages and independent inputs. The example expects exit 1 because the proposal needs a correction.

```sh
premisewire challenge verify "$before" "$work/request.json" "$work/reply.json" \
  --case parcel --status supported --receipt current \
  --expect "$seal" --latest "$latest" || test "$?" -eq 1
```

The outcome is `correct`. The checked answer is `unknown` with `receipt_current` false. All four changed jobs are needed to rule out a remaining failure. If the agents only disagree about the citation, ask the narrower question. A new attempt suffices, so its reply contains no job rows.

```sh
receipt_seal=$(premisewire challenge seal "$before" "$after" --case parcel --field receipt_current)
premisewire challenge plan "$before" "$after" --case parcel --receipt current \
  --binary > "$work/question.pwq"
premisewire challenge answer "$before" "$after" "$work/question.pwq" \
  --binary > "$work/witness.pww"
premisewire challenge verify "$before" "$work/question.pwq" "$work/witness.pww" \
  --case parcel --receipt current --expect "$receipt_seal" --latest "$latest" || test "$?" -eq 1
```

`--binary` controls output. Request and witness inputs accept either encoding, even in the same verification. One input can use `-` for stdin. Each transport message is limited to 16 KiB and a command accepts at most 8 MiB in total. The [wire reference](challenge-wire.md) covers both encodings.

### What the receiver should do

| Outcome | Exit | Meaning |
| --- | ---: | --- |
| `agree` | 0 | All requested fields agree at the selected capture |
| `correct` | 1 | Replace only the listed fields with the checked values in `answer` |
| `superseded` | 1 | The current fingerprint differs. Ask for a new exchange against the current capture |
| `unavailable` | 1 | The current fingerprint is unavailable. Wait for the observer |
| Invalid input | 2 | No resolution on stdout. Check the original files, pins and field selection |

Use `--unavailable` instead of `--latest` when the current observation cannot be checked. Both withheld outcomes have a null answer and an empty difference list. Even then, a malformed witness is rejected. A fingerprint mismatch alone cannot establish the direction of a change. The caller is responsible for choosing the current trusted observation.

**Agreement never grants permission to ship.** A correct claim can say that tests failed. A receipt-only answer never asserts a verdict. A valid exchange says nothing about events arriving after the latest check. For a newer capture, [refresh the verified exchange](refresh.md) or plan again, even if the verdict stayed the same.

## Use Python

This example exercises the two sides in one process. The receiver's `verify_challenge` call never reads the later capture. `latest=None` explicitly models an unavailable observation.

```python
import json
from pathlib import Path
from premisewire.challenge import (
    answer_challenge, challenge_seal, plan_challenge, verify_challenge,
)
from premisewire.challenge_binary import pack_challenge, unpack_challenge

before = json.loads(Path("examples/rerun/before.json").read_bytes())
after = json.loads(Path("examples/rerun/after.json").read_bytes())
proposal = {"receipt_current": True}
case_id = "parcel"
pin = challenge_seal(before, after, case_id=case_id, fields=list(proposal))
head = after["fingerprint"]
question = plan_challenge(before, after, case_id=case_id, claim=proposal)
request_bytes = pack_challenge(question)
request = unpack_challenge(request_bytes)
reply_bytes = pack_challenge(answer_challenge(before, after, request))
reply = unpack_challenge(reply_bytes)
result = verify_challenge(
    before, request, reply, case_id=case_id, claim=proposal, expected=pin, latest=head,
)
assert result["outcome"] == "correct"
assert result["answer"] == {"receipt_current": False}
assert reply["rows"] == []
```

Python accepts dictionaries and canonical UTF-8 JSON messages. Decode binary before passing it to the Python API. In Node.js, [use the independent implementation](../integrations/node/README.md#settle-a-release-challenge) with the same case, field selection and independently obtained pins.

## Start from two actual review files

The [paired trial](trial.md) records both answers separately. To prepare one request from a disputed case, choose the frozen sample, its independently retained design digest, both final response files, a case ID and the side making the proposal. For example, in the operator's working directory use the following command when the review of `run-09-1` produced a disagreement.

```text
premisewire challenge from-trial frozen.json design.json --expect "$design" \
  --responses left.json --responses right.json --case run-09-1 --side manual
```

The Python equivalent is `challenge_disagreement(frozen, design, expected=design_digest, responses=[left, right], case_id="run-09-1", side="manual")`. The command rebuilds the assignment and uses each reviewer's final answer. It requires a complete, disagreeing pair. It selects only fields where the two sides differ. It leaves out aliases, elapsed times, revision histories and the other side's values. The seal authenticates the evidence relative to trusted inputs. Keep the original response files if you need to audit who proposed a value.

Pass that request to `challenge answer` with the corresponding earlier and later captures. For a case inside a frozen pilot, `premisewire.pilot.replay_pilot_case` returns those captures under `before` and `after`. The response can show that neither reviewer supplied the right answer.

See the [measurements and counterexamples](challenge-results.md) before choosing a transport.
