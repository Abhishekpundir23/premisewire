# Confirm the report before showing its status

A print-shop assistant sees **Print Queue** and **Print Queue Delays**.
Someone asks how long jobs waited. If the delays report becomes unavailable,
a search for “Print Queue Delays” may still match “Print Queue”. Answering
about that other report would be a mistake even though the desk can read it.

A report menu lets a person confirm an exact visible name or decline.
The host rechecks the whole menu before it returns a status. The selector
never needs to see evidence, identifiers or the status of another report.

## Try it locally

Run the [example](../examples/report_menu_demo.py) from the project root.

```sh
export PYTHONPATH=src
python3 -m examples.report_menu_demo
```

```text
Which file shows how long the print jobs waited?
1. Print Queue
2. Print Queue Delays
3. Failed Prints
4. Filament Usage
0. None of these
Example user chose Print Queue Delays.
Print Queue Delays is supported (1 for, 0 against).
```

Use `--interactive` to choose a number yourself. Choose `0` for no report.
Try `--scenario revoked` or `--scenario corrected` to change the evidence or
permissions after the menu appears. Both scenarios exit with code 2 and
withhold the answer. Even another correction that leaves the status
supported can change the number of reports behind it.

For similar names, the optional [short question](report-focus.md) can
display the shared words once and offer the full list on demand. Keep
the full menu as the default when a person may need every alternative.

## Connect a host

Use a [panel](correction-panel.md) of **independently meaningful** claims.
Every report must be permitted to stand alone. Keep reconciled pairs or
other inseparable evidence in a full section display.

The host owns a trusted, ordered `catalog`. In Python, supply a tuple of
1–32 `(digest, label)` tuples. Each digest is the lowercase hexadecimal
SHA-256 of the original approved canonical edit bytes. Digests must be
distinct. Use 1–64 ASCII letters or digits with single internal spaces for
each label. Names must be unique ignoring case. Keep this mapping stable
for the request. It defines what each name means.

A request needs a fresh host-assigned identifier of 32 lowercase hexadecimal
characters. Keep the identifier, authenticated session and exact question
together. The question may contain Unicode and must take 1–512 UTF-8 bytes,
contain something besides ASCII spaces and exclude C0 and C1 controls and DEL.

```python
from secrets import token_hex

import premisewire as pw


def offer(question, capture):
    turn = token_hex(16)
    menu = pw.report_menu(question, turn, **capture())
    saved = pw.canonical(menu).encode()
    return turn, saved, menu["labels"]


def confirm(question, turn, saved, confirmed_name, capture):
    return pw.answer_report(saved, confirmed_name, question, turn, **capture())
```

The host's `capture()` returns the following keyword arguments on each call.

| Input | Trusted source |
| --- | --- |
| `panel` | Canonical bytes of the complete currently authorized group, up to 32,768 bytes |
| `current` | Checked journal for this publication |
| `catalog` | Ordered pairs from the host, including any unavailable reports |
| `latest` | Live callback returning one [group decision](correction-group.md#supply-a-coherent-permission-check) for exactly the selected names in catalog order |
| `resolve` | Local lookup from an authorized digest to its active [prepared reader](prepared-correction.md) |

The host can build the panel with `pw.correction_panel` using
`tuple((key,) for key, _ in catalog)` as the layout. Only digests from
the live decision reach `resolve`. The library checks the panel again
on both calls. Keep underlying journal access separately authorized.

## What to send

`report_menu` returns a dictionary with exactly three fields.

| Field | Meaning |
| --- | --- |
| `format` | `premisewire/report-menu/1` |
| `labels` | Names in the order authorized by the host |
| `ticket` | A digest binding the visible menu to this question, turn and checked panel |

Save the exact canonical menu bytes in the trusted host. Give an optional
local selector only the question and visible labels. Display those labels
and a separate way to decline. A suggested name is never confirmation.
If the UI accepts a number, resolve it using the exact menu the person saw.
Use the confirmed label with its original case, or Python `None` to decline.

`answer_report` accepts up to 4,096 canonical menu bytes. It returns
`label`, `status`, `support` and `opposition` for the confirmed claim, or
`None` for a checked decline. It refuses a different menu, selection
outside the menu, changed grant, different question, revised visible name
or new publication. On `pw.WireError` suppress the answer and start a new
request. A changed neighboring row also invalidates the old menu.

A [Node.js host](../integrations/node/README.md#confirm-a-report-name)
can reproduce the menu and answer independently. The ticket is lowercase
hexadecimal SHA-256 of canonical UTF-8 containing the following fields.

| Field | Value |
| --- | --- |
| `format` | `premisewire/report-context/1` |
| `question` | Exact question text |
| `request` | Host request ID |
| `panel` | Lowercase hexadecimal SHA-256 of the original canonical panel bytes |
| `labels` | Ordered visible names |

The ticket can be recomputed. A host must authenticate the caller and
the confirmation, keep the original request and close a completed turn.
The library does not store sessions or prevent a second use of an unchanged
turn. Treat the menu as private. Coordinate any revocation with actual
display because later changes cannot be detected after the final check.

See [the report selection study](../experiments/report_questions/RESULTS.md)
for the cost of relying on a guess.
