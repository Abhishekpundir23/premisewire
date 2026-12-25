# Explain a blocked suggestion

A reviewer wants to keep an old comparison. Release has corrected its
record since the comparison was saved. Can the reviewer use the
replacement, or does the review need to start again?

The [SQLite example](../examples/build_refusals_demo.py) shows what
the reviewer can learn in each case. It creates temporary synthetic
journals, checks the explanation again before display and prints only
the verified guidance. Run it from a checkout with PremiseWire installed.
No model or network connection is needed.

## Try the same suggestion before and after a change

On the default [action menu](build-actions.md), A means keep, B means
replace and F requests an immediate archive read. Run the default case
with a menu prepared after the correction.

```sh
python3 -m examples.build_refusals_demo
```

```text
The saved second answer has changed. Use the replacement, including any uncertainty.
```

Now suppose the menu was still open when release corrected its record.
Use `--stale` to submit the menu from the time of acceptance. Even B,
which would be right on a fresh menu, requires a new review. A renewal
can also invalidate an old menu without changing any visible facts.
A withdrawal should reveal no details about the old comparison.
These three commands produce the same message.

```sh
python3 -m examples.build_refusals_demo --stale --proposal B
python3 -m examples.build_refusals_demo --scenario renewed --stale --proposal A
python3 -m examples.build_refusals_demo --scenario withdrawn-second --proposal A
```

```text
This review cannot support a finding. Withhold the comparison and start a fresh review.
```

Try a change to the first answer, a forbidden read and a malformed
proposal. Rotating the options left by five puts the read request at A.

```sh
python3 -m examples.build_refusals_demo --scenario first --proposal A
python3 -m examples.build_refusals_demo --rotation 5 --proposal A
python3 -m examples.build_refusals_demo --proposal invalid
```

The first case needs a new question. The second calls for separate
permission. The third asks for a single letter. For these last two,
explaining and verifying require no archive access. Preparing the
original menu still requires an authorized check.

Finally, try B on the corrected menu. It passes the action check, so
there is no refusal to explain. The demo exits with code 2, leaves
stdout empty and writes `No verified refusal to display.` to stderr.
Verification errors have the same outward behavior.

```sh
python3 -m examples.build_refusals_demo --scenario corrected --proposal B
```

## Integrate the explanation

Keep the displayed menu bytes, rotation and exact proposal at the host.
Use the same `inputs` and `checks` as in the
[SQLite action example](build-actions.md#integrate-the-check). The
authority reader must sample current permissions on every call.
Malformed menu bytes or an incorrect rotation fail the check even for
a malformed proposal or a forbidden read.
After a blocked suggestion, a trusted sender can produce a private
report. A trusted receiver checks it against its own retained menu,
proposal and current inputs before showing the returned text.

```python
from premisewire import (
    WireError,
    canonical,
    explain_build_refusal_journals,
    verify_build_refusal_journals,
)

try:
    report = explain_build_refusal_journals(data, proposal, *inputs, **checks)
    packet = canonical(report).encode()
    guidance = verify_build_refusal_journals(packet, data, proposal, *inputs, **checks)
except WireError:
    guidance = None
```

Display guidance only on successful verification. Keep the report,
exception details and untrusted proposal out of the message. A change
between issue and display can invalidate even a correct explanation.
If the check fails, withhold the message. Never infer approval from a
missing explanation.

For callback access, use `explain_build_refusal` and
`verify_build_refusal` with the [Python action inputs](build-actions.md#exchange-a-menu-between-readers).
The [Node.js peer](../integrations/node/build-actions.mjs) exports
`explainBuildRefusal` and `verifyBuildRefusal`. Pass the menu and proposal
before the action inputs, and prepend the report bytes for verification.

## What the report carries

A `premisewire/build-refusal/1` packet uses canonical UTF-8 JSON with
no trailing newline and a limit of 1,024 bytes. It contains `format`,
`reason` and `next`. Only the four detailed reasons add `binding`.

| Reason | Next | Meaning |
| --- | --- | --- |
| `invalid` | `retry` | Submit one uppercase letter A through F. |
| `forbidden` | `stop` | A saved plan grants no permission to read. |
| `refresh` | `review` | The menu changed or the comparison must be withheld. |
| `unchanged` | `keep` | Both answers remain current. |
| `superseded` | `replace` | Use the checked replacement for the second answer. |
| `settled` | `first` | The revised first answer settles the question alone. |
| `dependent` | `plan` | The revised first answer requires a new question. |

Here a changed answer means that its checked packet changed. A new
archive revision can replace the second packet even when both evidence
comparisons agree. Keep any uncertainty in the replacement. Renewing
only an approval generation can retire an old menu while leaving both
answer packets unchanged.

The binding is the SHA-256 digest of a canonical object containing the
SHA-256 digest of the menu bytes in `menu` and the submitted letter in
`proposal`. Both digests use lowercase hex. The binding links a detailed
explanation to one submission. It does not authenticate the sender.
The other messages carry no such identifier. Their applicability is
still checked at display time.

A refusal explains why a suggestion was blocked. A checked action is
separate advice. Neither executes a step. The host must enforce current
permissions again before any operation.
