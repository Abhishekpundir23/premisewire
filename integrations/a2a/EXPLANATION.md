# Ask another agent which archive record to inspect

A completed Agent2Agent task can carry the [build explanation](../../docs/build-explanation.md)
without copying job names or the source captures into the response. Each
host needs its own authorized histories and independently pinned context.

Use `Route(task_id, context_id, artifact_id)` from [raw.py](raw.py) with
values assigned by the host. These identifiers select a delivery. They
do not authorize access. The [sender and receiver](explanation.py) use
the optional SDK, separate from the core wheel.

```python
from integrations.a2a.explanation import send_explanation, receive_explanation
from integrations.a2a.raw import Route

# Each side gets its route from its own trusted task registry.
route = Route(task_id, context_id, artifact_id)
wire = send_explanation(left, right, expected=collector_context, route=route)

# At the other service, pass the unmodified ProtoJSON response.
result = receive_explanation(wire, local_left, local_right,
                             expected=local_context, route=local_route)
```

The response contains one completed task, one artifact and one raw JSON
part. ProtoJSON encodes the bytes as base64. The [outer reader](adapter.py)
checks the original response against the SDK projection, then the receiver
checks the selected artifact, media type and raw part. Finally it verifies
the whole explanation against local histories, down to each conditional
count. The 4,096-byte cap applies to the entire encoded response. A host
must separately manage authentication, delivery and authorization. The task
status does not mean the archive was consulted or a release was approved.

## Offline check

With the [optional environment](README.md#reproduce) and `A2A_PYTHON` set
to its interpreter, run from the checkout.

```sh
d="$(mktemp -d)"
env -i PATH="$PATH" HOME="$d" TMPDIR="$d" "$A2A_PYTHON" -BI integrations/a2a/explanation.py
```

Using A2A SDK 1.4.1 and protobuf 7.37.0, all 1,024 synthetic responses
survived a full protobuf round trip. The largest ProtoJSON response was
1,170 bytes. Together the packets used 382,645 bytes, the protobuf
responses used 534,197 bytes and the ProtoJSON responses used 800,008
bytes. The sizes exclude input captures and transport.

Nine alterations per case were refused. They covered a different task,
context, artifact or attempt, a changed lookup or count, an extra poll,
a second part, noncanonical inner bytes and an oversized response. Separate
checks withheld an oversized send and refused a valid build review on the
explanation route. The experiment ran locally without network delivery.
