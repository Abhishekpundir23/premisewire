# Deliver a checked archive refresh

A review page can request a [new status](../../docs/build-refresh.md)
when someone returns. The sender and recipient each need the original
accepted answer, its protected bookmark and independent access to the
current host decision and worker journal.

```python
from integrations.a2a.refresh import receive_refresh, send_refresh

wire = send_refresh(previous, explanation, left, right, expected=context,
                    bookmark=bookmark, authority=active, lookup=read_worker,
                    route=source_route)
result = receive_refresh(wire, local_previous, local_explanation, a, b,
                         expected=local_context, bookmark=local_bookmark,
                         authority=local_active, lookup=local_read,
                         route=recipient_route)
```

The [route](raw.py) identifies one task, context and artifact in a
trusted registry. Authenticate the peers and select a new route for each
exchange. The completed task carries a single raw JSON packet. Only
`current` and `replaced` statuses contain a checked answer. The recipient
performs a new check. A changed generation may make a legitimate earlier
reply unverifiable. In that case start another review and withhold the
old finding.

## Offline replay

Use the [optional SDK environment](README.md#reproduce) and set
`A2A_PYTHON` to its interpreter.

```sh
d="$(mktemp -d)"
env -i PATH="$PATH" HOME="$d" TMPDIR="$d" "$A2A_PYTHON" -BI integrations/a2a/refresh.py
```

All 360 [scheduled displays](../../experiments/build_refresh/RESULTS.md)
matched after a protobuf round trip through A2A SDK 1.4.1 and protobuf
7.37.0. The largest ProtoJSON response occupied 1,310 of 4,096 permitted
bytes. Overall the inner packets used 162,894 bytes, binary responses
216,174 bytes and ProtoJSON responses 319,040 bytes.

The receiver rejected 3,000 cases. For every trial, three route changes
and an oversized envelope were refused before any host read. The other
checks covered changed status, a trailing byte, an old answer used as a
refresh and a later generation. In 120 cases the receiver also refused
a transition that had settled by the time of the second review. This was
an offline replay with synthetic hosts and no external delivery.
