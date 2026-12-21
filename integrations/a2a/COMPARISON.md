# Send a journal comparison in a completed A2A task

A QA desk sees a failure and recovery. A release desk receives the same records
in one atomic save. Their closing receipts match. The [comparison](comparison.py)
lets another reader check the different histories against its own copies of both
journals. The reader needs those histories before it can verify the report.

## What the recipient checks

1. The host supplies a `Selection` with the expected task, context and artifact
   IDs, one unsigned goal and two trusted journal pins in left-to-right order.
   Select these from local state on each side. The example uses deterministic
   IDs for the synthetic cases.
2. `send_comparison(left, right, selection)` compares the pinned histories and
   places the canonical UTF-8 JSON bytes in a single `Part.raw` with media type
   `application/json`. The A2A SDK encodes the bytes as base64 in ProtoJSON.
3. Pass the original response bytes to `receive_comparison(raw, left, right, selection)`.
   The [adapter](adapter.py) checks the expected completed task, context and sole
   artifact before any fields are discarded. Keep the original bytes because
   reserializing a parsed response can erase unexpected fields or aliases.
4. The recipient checks the entire artifact, including its ID, exact part shape
   and media type. It decodes the payload and calls [verify_comparison](../../src/premisewire/journal_comparison.py).
   Only an exact byte match returns the locally computed comparison.
   A valid comparison can report disagreement or uncertainty.

**The 4,096-byte limit applies to the entire ProtoJSON response.** Both sides
withhold larger responses. In a separate 16-record example, a 3,728-byte packet
became 5,254 bytes with the wrapper and base64. This is a limit of the local
review adapter. There is no truncation, external file lookup or fallback.

## Offline results

All 32 [scripted pairs](../../experiments/journal_comparison/cases.py) passed
through the SDK's complete protobuf response and back to ProtoJSON. The
receiver reconstructed both histories separately. Every comparison matched the
original packet and the release application's decision fields.

| Representation | Total bytes across 32 pairs |
| --- | ---: |
| Canonical comparison alone | 36,514 |
| Complete binary protobuf response | 41,250 |
| Complete SDK ProtoJSON response | 57,748 |

Individual ProtoJSON responses ranged from 1,390 to 2,358 bytes. The receiver
rejected all 448 invalid checks. Each pair exercised six wrong host selections,
a changed verdict, a trailing newline in the packet, a changed media type, a
text part, an extra part, a filename, a field alias and a 4,097-byte response.
The same response with outer whitespace up to 4,096 bytes passed.

The replay runs locally in one process. It exercises SDK serialization and
verification without network delivery, discovery, authentication or live
agents. A host still has to authorize access and check freshness. A completed
task does not grant release authority.

## Reproduce

Use the [optional environment](README.md#reproduce) with Python 3.12,
`a2a-sdk==1.4.1` and `protobuf==7.37.0`. Set `A2A_PYTHON` to that environment's
Python executable. From the repository root run

```sh
d="$(mktemp -d)"
env -i PATH="$PATH" HOME="$d" TMPDIR="$d" "$A2A_PYTHON" -BI integrations/a2a/comparison.py
```

On Python 3.12.13 the SHA-256 of the canonical summary including its final
newline was `5206e4172728609bd5b5289eaff2d9c61e699bfc0ff59b2b82c7567054cf4f6d`.
