# Receive one review artifact with the A2A Python SDK

A build agent finishes an Agent2Agent task. The reviewer needs to know whether the report is still available. The task can stay completed even after access to the report changes.

The [offline replay](replay.py) creates two separate desks with the same synthetic job history and different tickets. The producer returns a [PremiseWire offer](../../src/premisewire/review_exchange.py) as one structured part of an [A2A 1.0 artifact](https://a2a-protocol.org/latest/specification/#417-artifact). The [official Python SDK](https://pypi.org/project/a2a-sdk/1.4.1/) supplies the generated messages, required-field checks and ProtoJSON parser. The test wraps the artifact in a completed task, serializes the whole response to protobuf, restores it and passes the resulting ProtoJSON bytes to the recipient.

A [fresh review](REFRESH.md) lets the receiving service check the active permission and archive again. The task can complete with no current finding.

A [checked archive answer](ANSWER.md) binds one local publication record to a verified question. Each service checks the history and obtains its own archive permission.

See also the [verified archive question](EXPLANATION.md) for two build histories and the [journal comparison](COMPARISON.md) for two saved journals. These routes have separate payload verifiers.

## What to check before accepting

1. The host authenticates both peers, selects the request and binds the expected task and context IDs to its local route. These IDs come from trusted state outside the response. The exchange uses the same task ID.
2. Keep the original response bytes. Call [review_artifact](adapter.py) with those bytes and the expected IDs. This example accepts at most 4,096 bytes, one completed task with a context ID, one artifact and no additional task fields. Its status contains just the state. The general [A2A task schema](https://a2a-protocol.org/latest/specification/#411-task) allows other shapes.
3. Pass the entire returned artifact to `ReviewExchange.accept` with `encoding="a2a"`. The recipient checks the offer against its own selection and contacts the producer for fresh confirmation. It repeats those checks on `read`. The producer checks the returned receipt against its original offer on an authenticated channel.

The adapter compares the decoded input to what the SDK projects back to JSON. This matters because the SDK's lenient parser can silently normalize input. In the replay, an alias for `mediaType`, an empty artifact name, null metadata and an unknown field all produced the same SDK object as the unmodified response. The adapter refused each altered input. Projecting just the first part's data would also lose the artifact ID and any sibling parts.

## Results

On the valid exchange, the two selected fields agreed with local review evidence, including a Boolean false. After the producer withdrew access, local values were unchanged but a fresh exchange read withheld the report. Reopening the recipient and resending the original artifact recovered the same receipt with the producer offline.

| Check | Refused cases |
| --- | ---: |
| SDK normalization would drop or rename input | 4 |
| Wrong task, wrong context, unfinished state, zero or multiple artifacts, conflicting part contents, duplicate JSON key or oversized response | 8 |
| SDK round trip preserved the artifact, but its offer had extra data, changed media type, another part, a different ID or a binding to a different task | 5 |

| Measured object | Compact JSON bytes | Binary protobuf bytes |
| --- | ---: | ---: |
| Offer alone | 111 | — |
| Artifact including the offer | 243 | 205 |
| Task containing the artifact | 396 | — |
| Complete `SendMessageResponse` | 405 | 291 |

Each row includes its contents. The SDK's JSON output with spaces measured 423 bytes. The fixture uses a 36-character task ID and a 36-character context ID. The separate PremiseWire probe, confirmation and receipt measured 186, 269 and 114 compact JSON bytes. A fresh read needs another probe and confirmation. These counts exclude transport headers, authentication and provisioning.

The experiment runs in one interpreter. It simulates the authenticated calls locally. It does not exercise discovery, network transport, streaming, version negotiation or external agents. It checks one application profile and makes no general conformance claim.

## Reproduce

From the private checkout, use Python 3.12 and uv. Installing the pinned SDK and protobuf runtime requires access to a package index or local cache. The replay runs offline in a disposable environment. The core package has no dependency on either library.

```sh
d="$(mktemp -d)"
uv venv --python 3.12 "$d/env"
uv pip install --only-binary=:all: --python "$d/env/bin/python" a2a-sdk==1.4.1 protobuf==7.37.0
env -i PATH="$PATH" HOME="$d" TMPDIR="$d" "$d/env/bin/python" -BI integrations/a2a/replay.py
```

On Python 3.12.13 with PremiseWire 0.40.0, the canonical output including its final newline had SHA-256 `72efc1af55564d662408e91bb496fa6da540765836c14513f33e5566af2084ae`.
