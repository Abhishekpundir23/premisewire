# Refresh protocol, version 1

The receiver has baseline A, the original proposal, a [challenge request and witness](challenge-wire.md) for B, and a trusted seal for that pair and field set. The sender also has the original request. The target is a distinct successor C. Keep the same baseline, case, fields and proposed values throughout the exchange.

## Observer and sender

Validate the captures and all three relations A → B, B → C and A → C under the existing GitHub checks rules. Reject a C fingerprint equal to either A or B. A and B can coincide. Monotone job progress is required within an attempt. A rerun cannot use an earlier job ID. The host must establish observation order, including between queued states that are otherwise indistinguishable in time.

Use the [challenge hash and encoding rules](challenge-wire.md#canonical-form). Compute `old` and `fresh` as the field-specific challenge seals for A → B and A → C. The independently supplied renewal is

```text
H(["premisewire/refresh-seal/1", old, fresh])
```

This binds the two selections to one original receipt and to the B and C fingerprints. The seal does not depend on the proposed values. The receiver checks the exact local proposal against the original request. The witness and refresh each identify that request by its hash, which includes the values.

The sender replays the original request and constructs a fresh A → C challenge with the same proposal. For every fresh job selection, send a null marker if the exact triple at that index was disclosed in the old reply. Otherwise send the new triple. An undisclosed job cannot be referenced. Selection follows the canonical A → C rules even if a different choice of row could have been cheaper to reuse.

## Refresh packet

Use exactly the following members, subject to the same 16 KiB limit per JSON or binary message. The standard job index order and bit numbering apply.

| Member | Meaning |
| --- | --- |
| `format` | `premisewire/refresh/1` |
| `request` | `H(original request)` |
| `after` | C fingerprint |
| `attempt` | C attempt |
| `changed` | A → C mask of all changed jobs, including hidden rows |
| `ask` | Increasing list of selected A → C job indices |
| `rows` | One triple or null for each index in `ask`, in order |

A missing job is the triple `[null,"missing",null]`. A bare `null` refers to an earlier disclosure. If the earlier triple represented a missing job, the reference still means that exact triple. Repeating an identical triple instead of referencing it is invalid.

### PWR1 encoding

Concatenate these fields in order. Integers are unsigned big-endian, digests are raw bytes, and masks use bit 0 for the first job. The fixed portion is 82 bytes.

| Byte offset | Length | Content |
| ---: | ---: | --- |
| 0 | 4 | ASCII `PWR1` |
| 4 | 32 | Original request hash |
| 36 | 32 | C fingerprint |
| 68 | 8 | Positive JSON-safe attempt number |
| 76 | 2 | All changes relative to A |
| 78 | 2 | Selected jobs |
| 80 | 2 | Reused jobs |
| 82 | Variable | Non-reused disclosures in ascending index order, using [PWW1 row tags](challenge-wire.md#binary-form) |

The reuse mask must be a subset of the selection, which must be a subset of all changes. The number of encoded rows is the population count of selected bits minus the population count of reused bits. Reject trailing bytes and noncanonical representations. A successful decode establishes structure only.

## Receiver algorithm

1. Obtain a trusted opening fingerprint. Verify the original exchange as a historical statement about B using its own target and the trusted old seal. Do not expose that answer as current.
2. Check the original request hash and expand every reference from the previously disclosed row at the same index. Recompute the A → C seal from the expanded rows, mask, target, attempt, baseline, case, indices and original fields. Check the renewal against the trusted value.
3. Rebuild the complete fresh request and reply. Hash the new request for the new reply. Apply all ordinary [receiver checks](challenge-wire.md#receiver-checks), including sufficiency and rejection of redundant rows.
4. Check visible B → C continuity. Reject reversed attempts, moved or reused IDs, and same-attempt changes to a completed job, changes of identity or phase regressions. During one attempt only a queued-phase job can return to its original A row after a change. Hidden rows and workflow metadata still require full validation by the observer.
5. Obtain the closing fingerprint after validation. A missing observation at either read means `unavailable`. Otherwise any mismatch with C means `superseded`. Validate all supplied digests even when another observation is missing.
6. With two matching observations, publish the new A → C resolution and reconstructed exchange. On any invalid input fail without publishing a result. See [freshness limitations](refresh.md#observe-the-head-twice).

### Result

`premisewire/recheck/1` contains `format`, `case`, `request` (original request hash), `after` (C fingerprint), `outcome`, `answer`, `differences`, `changed_fields`, `reused` and `exchange`. The last four are respectively the sorted field names differing from the proposal, sorted field names whose checked values changed since B, ascending reused indices, and the canonical `{request, reply}` for A → C. An answer matching the proposal gives `agree`, otherwise `correct`. Withheld results have null `answer` and `exchange` and three empty lists.

## Test vector

Use the [Python example](refresh.md#use-python) with pilot case `run-01-1`. It requests both fields. Job 0 went missing and job 1 passed on a rerun. The renewal is `ea9e223ce547a6e9c6cba2bb66fe217c5074f01eabc450d3f4b23988df9aa409`. The complete PWR1 packet is 92 bytes.

```text
505752315c00900da61badc499a7a3c55b93fa9f698af96a41e167a044dab97708ad2deb084ef652905913b29f22693b4c2a46a718775195fb18c89428a92e3b3920025500000000000000020003000300000006000000002b82eaf9
```
