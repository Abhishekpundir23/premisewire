# Challenge protocol, version 1

A sender can justify a verdict, the currency of an earlier receipt, or both. Start with [the exchange guide](challenge.md) for the trust assumptions. The input is a pair of [GitHub checks captures](reruns.md) for the same repository, workflow, run, commit and set of 1–16 required job names. The receiver holds the earlier capture. The trusted observer and planner must validate **both** captures and their ordering.

## Canonical form

Use compact UTF-8 JSON with keys in Unicode scalar order, no BOM, no whitespace outside strings, no duplicate keys and no unpaired surrogates. Use literal Unicode without normalization, short escapes for backspace, tab, newline, form feed and carriage return, lowercase `\u00xx` for other controls below U+0020, and escape quote and backslash. Integers use shortest decimal notation. No floats or extra members. Allow at most one optional terminal LF for JSON transport. Each request and witness has a 16,384 byte limit including framing within that message. A binary record needs an external message boundary.

`H(x)` is the 64 lowercase hex digits of SHA-256 over the canonical JSON bytes of `x` without LF, even for binary transport. Capture fingerprints and receipt hashes refer to the values reconstructed from the validated capture. Treat a digest as a commitment. Anyone can compute it. A host must supply the expected commitment and current fingerprint through an independent trusted path.

Order job names by Unicode scalar value. Job 0 corresponds to the low bit of a mask. A row is `[id,status,conclusion]`, including nulls. Positive job IDs and attempt numbers range from 1 through 9,007,199,254,740,991. A missing job is `[null,"missing",null]`. An unfinished job has a null conclusion. Only `success` supports the job, `failure` and `timed_out` refute it, and every other state is unknown.

## Records

| Request member | Value |
| --- | --- |
| `format` | `premisewire/challenge/1` |
| `case` | Full match of `[a-z][a-z0-9_-]{0,47}` |
| `claim` | Nonempty subset of `status` (one of `supported`, `refuted`, `unknown`) and `receipt_current` (boolean) |
| `ask` | Strictly increasing array of selected indices from 0 to 15. May be empty |
| `seal` | Commitment computed below |

| Witness member | Value |
| --- | --- |
| `format` | `premisewire/witness/1` |
| `request` | `H(request)`, including the proposed values |
| `after` | Later fingerprint |
| `attempt` | Later attempt number |
| `changed` | Mask of **every** index whose row changed, including undisclosed rows |
| `rows` | Exactly one later row for each index in `ask`, in that order |

The seal is `H` of this ordered array, with identifiers replaced by values.

```text
["premisewire/challenge-seal/1", case, before.fingerprint, H(before.receipt),
 after, attempt, changed, sorted_keys(claim), ask, rows]
```

Use `["receipt_current","status"]` for the two-field list. The observer can pin the field set before the agent proposes any values. The receiver must compare the actual claim, case and seal with its own inputs. The evidence holder reconstructs the selection and seal before returning rows.

## How to choose the fewest observations

The measure is the number of raw job rows needed to derive the **exact answer**. The receiver knows the change mask, attempt and unchanged rows. It treats each omitted changed row as independently capable of any of the three states. It draws no inference from the planner's choice of indices, the value of a hash or an assertion about a hidden row.

1. For `status`, an unchanged failure already refutes the checks. Otherwise disclose the first changed failure if there is one. If there are none, disclose every changed row. A single remaining hidden failure could turn an unknown or supported verdict into a refutation.
2. For `receipt_current`, a later attempt expires the receipt immediately. Within an attempt a completed job cannot change. The first changed row with a decisive result suffices to show a new fact, which expires the receipt. If none exists, all changed rows are needed to establish that absence.
3. When both fields are requested, first select for `status`. If that selection is nonempty it contains either a failure or every changed row. Either suffices for the receipt test. Otherwise apply step 2. Break ties by lowest job index.

These rules meet the lower bounds for zero, one and all rows under that model. They make no claim about minimum bytes, other proof systems or what an observer can infer by combining multiple requests.

## Receiver checks

Recompute the request hash and seal. Check mask bounds against the earlier capture, attempt order, changed row values, names by index and IDs. In the same attempt a present job retains its ID, a completed job stays fixed, and a job may move within the queued phases or advance to running and completed. A missing job can appear. A completed workflow cannot change within an attempt. A later attempt must use new IDs and cannot retain any nonmissing row. Check for duplicate IDs among disclosed and known jobs. A matching capture fingerprint precludes any row or attempt change. Full validation of omitted jobs and workflow metadata remains the observer's responsibility.

Infer both requested fields from the unchanged and disclosed rows. Reject if any answer is indeterminate due to omissions. A determined verdict of `unknown` is valid. Remove each selected row in turn while keeping the mask fixed and reject if any removal leaves all requested answers derivable. Perform those checks even if freshness will fail.

Return exactly `format` (`premisewire/resolution/1`), `case`, `request` (`H(request)`), `outcome`, `answer` and `differences`. Missing observation (explicit null) means `unavailable`. A different valid fingerprint means `superseded`. Both produce null `answer` and an empty difference list. At an equal fingerprint return only the requested fields in `answer` and the sorted names of differing fields in `differences`. A nonempty difference list yields `correct`, otherwise `agree`. Invalid records are errors and produce no resolution. No outcome authorizes a release.

## Binary form

Concatenate fields in the order shown. All integers are unsigned big-endian. Write digests as 32 raw bytes. Validate lengths, ranges and field shapes. No padding or trailing data is allowed.

| Frame | Ordered layout |
| --- | --- |
| Question | ASCII `PWQ1`, seal, u16 ask mask, u8 flags, remaining 1–48 bytes of ASCII case ID |
| Witness | ASCII `PWW1`, request digest, after digest, u64 attempt, u16 changed mask, u8 row count, rows |

Flags are the sum of two codes. For status use 0 absent, 1 supported, 2 refuted or 3 unknown. For the receipt use 0 absent, 4 current or 8 stale. Accept only flags 1–11. The witness row count cannot exceed the number of bits set in the change mask.

Each row starts with a u8 tag. Except for tag 0, a u64 job ID follows. Additional bytes occur only for tags 9–72.

| Tag | Decoded job |
| --- | --- |
| 0 | Missing, no ID bytes |
| 1–5 | `requested`, `pending`, `waiting`, `queued`, `in_progress` respectively |
| 6–8 | Completed with `success`, `failure`, `timed_out` respectively |
| 9–72 | Completed with exactly tag minus 8 ASCII conclusion bytes matching `[a-z][a-z0-9_]{0,63}`. Reject the three conclusions with dedicated tags |

Structural decoding alone cannot establish the relation between captures. Pass decoded records through the semantic checks above.

## Interoperability example

Use `examples/rerun/before.json` and `after.json`, case `parcel`, and `{"receipt_current":true}`. The later attempt is 2, the change mask is 15 and neither record requires any job row. The expected answer is `{"receipt_current":false}`. The question and witness in hex are respectively

```text
5057513106b32cb9cfdd5ac3ebfd0b3536bf6390e06ce848a966e519e48df67f8170519c00000470617263656c
50575731b892b5bb24c9046c40ef58165ecd89a74a6e1e6f8c7702fa16504e346aba060b4191b244d53487ca391730bfb306d162750779cc68cabcd91a19a95de45618d90000000000000002000f00
```
