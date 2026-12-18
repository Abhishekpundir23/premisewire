# Report a correction without assuming the build still has that status

A reviewer saw a build fail. The first new event is its recovery at revision 3. The team could already be testing a different build. Keep those questions separate.

The trusted host can render a fixed explanation and compare an optional model proposal. It never displays model prose. The report does not confirm a display, grant access, ask for more evidence or approve a release.

## Run a checked report

Use Python 3.11 or later from the checkout. The example creates a disposable desk with three synthetic notes for Mira.

```sh
d="$(mktemp -d)"
PYTHONPATH=src python3 examples/review_tool_demo.py --write-case "$d"
PYTHONPATH=src python3 -m premisewire observer report "$d/feed.json" \
  --database "$d/desk.db" --case reviewtool --reviewer mira --id brief \
  --expected "$(cat "$d/expected.txt")" --pending "$d/pending.json" --packets "$d/packets.json"
```

The text reads “At revision 3, the build verdict changed from refuted to supported. The current build needs a separate check.” The claim is `{"event":"passed","revision":3,"now":"unverified"}`. In a real workflow obtain the publication digest from an independent authority. Use a separate [current observation](observer.md) before reporting a live verdict.

## Test a proposal that goes too far

Use the same shell. This proposal gets the recovery right and adds an unsupported claim that the current build passes. The command prints the same host text, sets `comparison` to `mismatch` and exits 1.

```sh
printf '%s\n' '{"event":"passed","revision":3,"now":"pass"}' |
  PYTHONPATH=src python3 -m premisewire observer report "$d/feed.json" \
    --database "$d/desk.db" --case reviewtool --reviewer mira --id brief \
    --expected "$(cat "$d/expected.txt")" --pending "$d/pending.json" \
    --packets "$d/packets.json" --proposal -
```

| Exit | Comparison | Display policy |
| --- | --- | --- |
| 0 | `absent` or `matched` | Show the checked host text. A match covers three claim fields only. |
| 1 | `mismatch` or `invalid` | Discard the proposal. The independent text and claim remain available. |
| 2 | No report | Check the host inputs, publication, evidence and tickets. Never fall back to an earlier answer. |

The host supplies every path, the recipient, case, digest and note ID. Use `--proposal -` for untrusted text on stdin or pass a host-selected file. The command validates and pins the entire [review queue](review-tool.md) before reading a proposal, then verifies it again. A revoked grant, a confirmed neighboring ticket or a new publication invalidates the report even when the model supplies a matching answer. Keep the original queue fixed for a task. A new command binds to whatever files the host provides at its own startup.

An oversized input is treated as invalid after reading at most 513 bytes. A missing file is an input error. The host must still enforce a time limit for a producer that never closes its stream and check access at delivery. Never give a model independent file or shell access to private records through this integration.

## Use the renderer in Python

The library takes the trusted `structuredContent` from a successful `get_review_cause` call. It validates the shape of this value. The caller remains responsible for authenticating the source, obtaining a fresh result **after** waiting for the model, checking the requested identity and enforcing delivery. The example stands in for a verified lookup.

```python
from premisewire.review_report import present_review

row = {
    "id": "audit",
    "attention": "new",
    "cause": {"kind": "change", "revision": 2, "fields": {"receipt_current": [True, False]}},
}
proposal = '{"event":"expired","revision":2,"now":"unverified"}'
report = present_review(row, proposal=proposal)
assert report["comparison"] == "matched"
assert report["claim"]["now"] == "unverified"
assert "receipt" in report["text"]
```

## Proposal language

Supply a single UTF-8 JSON object of at most 512 bytes with exactly three keys. Key order and JSON whitespace are immaterial. Duplicate keys, floats, extra fields, prose and Markdown fences are invalid. The revision is a JSON integer from 1 through 256 or null. A reported change needs an actual transition and therefore starts at revision 2 or later.

| `event` | `revision` | Meaning |
| --- | --- | --- |
| `passed`, `failed`, `unknown` | First affected revision | The new status became supported, refuted or unknown. |
| `expired`, `renewed` | First affected revision | The original receipt stopped matching or matched again. |
| `changed` | First affected revision | Both selected fields changed together. Read the host text for direction. |
| `lost`, `restored` | First affected revision | Evidence disappeared or returned. No state is inferred across a gap. |
| `access`, `withheld` | null | Permission or confirmation changed, or the comparison was withheld. |
| `open`, `clear` | null | A previous issue remains open or this note needs no further review. |
| `unsure` | null by convention | Model abstention. This cannot match a determined host event. |

The `now` field accepts `pass`, `fail` or `unverified`. Only `unverified` matches historical evidence. A recognized label paired with a wrong revision, an inappropriate null or an assertion about the live build yields `mismatch`. The check does not establish the truth of unrelated prose, the contents of a hidden note or the current state of the build.

[See the paired model comparison](../experiments/retelling/RESULTS.md) for the difference between a parseable answer and a correct one.

To fill a single cell in a table, [read one historical value](review-direction.md) under the same ticket checks.
