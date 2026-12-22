# Carry one checked archive answer

The sender and receiver use the [same packet](../../docs/build-answer.md)
as Python, Node.js and the CLI. Each host independently approves a route,
a specific build explanation and a local record for that question. The
response transports only the answer. No lookup runs on the receiver until
it accepts the envelope, the local explanation and the local grant.

```python
from integrations.a2a.answer import receive_answer, send_answer

response = send_answer(explanation, left, right, expected=context, grant=grant,
                       lookup=local_read, route=source_route)
checked = receive_answer(response, other_explanation, other_left, other_right,
                         expected=other_context, grant=other_grant,
                         lookup=other_read, route=recipient_route)
```

The [route](raw.py) selects one task, context and artifact from a trusted
registry. Use a distinct task for each reply. Only accept a completed task
with exactly one raw JSON part and the expected identifiers. The host
handles authentication, authorization and delivery. A completed task can
still report an inconclusive answer.

## Reproduce

With the [optional SDK](README.md#reproduce) and `A2A_PYTHON` set to its
interpreter, run from the checkout.

```sh
d="$(mktemp -d)"
env -i PATH="$PATH" HOME="$d" TMPDIR="$d" "$A2A_PYTHON" -BI integrations/a2a/answer.py
```

All 1,794 [synthetic archive records](../../experiments/build_answer/RESULTS.md)
produced the same answer bytes after an SDK 1.4.1 and protobuf 7.37.0
round trip. The largest ProtoJSON response was 906 of 4,096 permitted
bytes. The entire sample used 779,620 inner bytes, 1,045,132 protobuf
bytes and 1,547,528 ProtoJSON bytes. This excludes local inputs and
network framing.

Per case, the receiver refused three route changes, a missing grant,
a changed attempt and an oversized envelope before opening the record.
It also refused a changed decision, an appended newline, an explanation
in place of an answer and a substituted local revision. Both hosts ran
in one offline process using copies of the same synthetic inputs. No
live delivery or remote permission system was exercised.
