# Clarify a report name

A dispatcher asks about the south stops on a morning route. The desk has
three morning reports, plus three unrelated choices. It can ask one short
question and offer the full list on demand. No model is required.

## Try the parcel desk

Run the [example](../examples/report_focus_demo.py) from the project root.

```sh
export PYTHONPATH=src
python3 -m examples.report_focus_demo
```

```text
Which morning route shows the stops in the south?
Choose a report
Morning Route … Stops
1. North
2. South
3. West
a. Show all reports
0. None of these
Example user chose 2.
Morning Route South Stops is supported (1 for, 0 against).
```

Use `--interactive` to choose, `--show-all` to see a scripted expansion
or `--scenario renewed` to change a grant while the person is deciding.
A withdrawal (`revoked`) or new observation (`corrected`) also blocks
both confirmation and expansion. Failure exits with code 2.

The scripted expansion deliberately picks **Late Parcels**. That report
is available, but it does not answer the dispatcher's original question.
The host checks permission and evidence for the confirmed name. It cannot
guarantee that a person chose the name they meant.

## Connect a desk

Start with the [full report menu](report-menu.md#connect-a-host). The host
owns the authenticated request, trusted ordered catalog and stable display
permission for these independently readable reports. Use a new request ID
for every new question. Use fresh evidence and a live authority callback
on every call, even for a decline.

```python
from secrets import token_hex

import premisewire as pw


def ask(question, capture):
    turn = token_hex(16)
    view = pw.report_focus(question, turn, **capture())
    saved = pw.canonical(view).encode()
    names = [
        " ".join(filter(None, (view["prefix"], row, view["suffix"])))
        for row in view["rows"]
    ]
    return turn, saved, view, names


def show_all(question, turn, saved, capture):
    menu = pw.expand_report(saved, question, turn, **capture())
    return pw.canonical(menu).encode(), menu["labels"]


def confirm(question, turn, saved, name, capture, *, expanded=False):
    check = pw.answer_report if expanded else pw.answer_focus
    return check(saved, name, question, turn, **capture())
```

Keep `turn`, `saved`, the exact question, row mapping and current screen
in the trusted host. Present each row together with its heading. Make the
full name accessible to a screen reader. Provide a separate decline action
and, whenever `more` is true, an action to show all reports.

- For a direct choice, use the full name corresponding to the person's
  selection in `names`. For a decline use `None`. Call `confirm` with
  the original saved bytes. A bare fragment such as `South` is invalid.
- For expansion, call `show_all` first. Replace the host's stored bytes
  and row mapping with the returned pair. Wait for another explicit
  selection or decline. Call `confirm` with those new bytes and
  `expanded=True`. A report omitted from the short screen can be chosen
  on this full screen.
- On `pw.WireError`, discard the old display and start a new request.
  A different grant generation or publication invalidates the whole menu
  even if the selected report's status stayed the same.

To keep the original heading and positions instead, follow the
[append guide](report-append.md) when `more` is true.

For a replacement list, a choice number is local to the exact screen a person saw. Never reuse it
across expansion. Authenticate the response and bind it to this screen
and session. Close the turn after a choice or decline. The library does
not persist sessions, consume a ticket or distinguish a person's choice
from a model suggestion. Coordinate display with permission changes.

## What crosses the boundary

The [Node.js implementation](../integrations/node/README.md#ask-a-shorter-question)
reproduces the same canonical UTF-8 bytes. A focus packet has exactly six
fields and is limited to 4,096 bytes.

| Field | Meaning |
| --- | --- |
| `format` | `premisewire/report-focus/1` |
| `ticket` | Original [report menu ticket](report-menu.md#what-to-send) binding all authorized names, panel, question and request |
| `prefix` | Exact shared leading words, possibly empty |
| `rows` | Remaining nonempty words of each shown name in host order |
| `suffix` | Exact shared trailing words, possibly empty |
| `more` | True when any permitted name is absent from this view |

Join the nonempty prefix, row and suffix with one space. If either edge
is present, display a blank marker in place of the row in the heading.
Keep the decline and expansion actions distinct from all names.
The packet contains no report statuses. Treat the names and ticket as
private. Anyone can recompute a digest. It cannot authenticate a sender.

The short view and the full menu share a ticket. On each expansion or
reply the verifier independently rebuilds the full menu, derives the
short view and compares the entire original byte string. A direct answer
then passes through the ordinary full-menu check. A confirmed reply
returns only `label`, `status`, `support` and `opposition`.

## How the first screen is chosen

1. Extract runs of ASCII letters or digits from the question. Lowercase
   those runs and retain the first occurrence of each. Count distinct
   shared words per visible label, ignoring case.
2. Consider each question word shared by two to four labels that include
   **all** highest scoring labels. Use the smallest such set. Break ties
   in question order. Otherwise keep all labels. Preserve host order.
3. For two or more names, try removing common leading and trailing words
   with exact case. Keep at least one word per row. A shortened row must
   never occur as a contiguous phrase in any other authorized label,
   ignoring case, even if that other name requires expansion. Remove as
   many words as possible, preferring a longer prefix on ties.
4. Count the heading once with one word for the blank. Add the row words
   and three words for “Show all reports” if needed. If this fails to
   save words, use the original full names with empty edges and `more`
   set to false. Opening the full view remains valid even then.

The matching rule is deliberately narrow. A related name can still mean
the wrong report. The [comparison](../experiments/report_focus/RESULTS.md)
found that inspecting the full list before declining can cost more than
starting with it. Use this view only when a person can inspect the
alternatives and confirm a name.
