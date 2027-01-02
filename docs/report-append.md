# Show more reports without moving the first choices

A traveler sees three ferry routes and opens **Show all reports**.
West was second. It should stay second, even if the catalog normally
puts Airport Shuttle there. The host can append just the missing names
and check both the position and full name when the traveler confirms.

## Try the ferry desk

The [example](../examples/report_append_demo.py) runs locally with a
temporary SQLite desk. From the project root run

```sh
export PYTHONPATH=src
python3 -m examples.report_append_demo
```

```text
Can I see the harbor ferry departures?
Choose a report
Harbor Ferry … Departures
1. East
2. West
3. Island
a. Show all reports
0. None of these
Example user chose a.
Other reports
4. Airport Shuttle
5. Baggage Desk
6. Shuttle Delays
Example user chose 2.
Harbor Ferry West Departures is supported.
```

Add `--interactive` and try `a` followed by `4` to open Airport Shuttle,
or `0` to decline. With `--scenario renewed` the desk renews the airport
grant after opening the alternatives. Even West needs a new confirmation.
Add `--before` to change the grant before expansion. The desk also refuses
a withdrawal (`revoked`) or a new observation (`corrected`) and exits
with status 2.

## Connect a host

Start with the [short question](report-focus.md#connect-a-desk). Its
`ask` function returns a request ID, the original canonical bytes, the
view and the full names in display order. Keep those values in the
authenticated session. For a choice before expansion use `answer_focus`.
Offer expansion only if `view["more"]` is true.

```python
import premisewire as pw


def add_rows(question, turn, saved, names, capture):
    more = pw.append_reports(saved, question, turn, **capture())
    display = names + more["labels"]
    return pw.canonical(more).encode(), display


def finish(question, turn, saved, extra, selection, capture):
    return pw.answer_append(saved, extra, selection, question, turn, **capture())
```

1. When the person asks for more, call `add_rows` with fresh host
   inputs. Preserve the first heading, rows and selection controls.
   Add **Other reports** and the new full names in the returned order.
   Give each control its full accessible name. Remove **Show all reports**
   and keep **None of these** available.
2. Bind each control to its one-based position and exact full name in
   `display`. Wait for a new explicit choice. Pass the confirmed pair,
   such as `(2, "Harbor Ferry West Departures")`, or `None` for a decline
   to `finish`. The pair `(2, "Airport Shuttle")` fails even though both
   parts belong to the full catalog. A successful answer has `label`,
   `status`, `support` and `opposition`. A checked decline returns `None`.
3. On `pw.WireError` clear the display and request fresh confirmation.
   A changed publication, withdrawn name or renewed grant can invalidate
   both packets. Never retry a selection against a different screen.

The host owns the session, answer deadline and one-time use of the turn.
Check which screen the person is responding to even when a control
has kept its position. Coordinate display with permission changes. A
model suggestion cannot establish consent or prove which report a person
meant. The [full menu](report-menu.md) is the default.

## Packet and verification

Retain the exact original focus packet and the addition as separate
canonical UTF-8 byte strings of 1 to 4,096 bytes each. The addition has
exactly three fields.

| Field | Meaning |
| --- | --- |
| `format` | `premisewire/report-append/1` |
| `focus` | Lowercase hexadecimal SHA-256 of the original focus bytes |
| `labels` | All remaining permitted full names in catalog order, at least one |

The focus ticket already covers the full allowed menu. On expansion both
[readers](../integrations/node/README.md#keep-the-original-positions)
rebuild the menu and require the exact short view. On confirmation they
repeat this check, recompute the addition, match its entire contents
and validate any pair against the combined display. The ordinary full
menu check runs again, including on a decline. A digest connects the two
packets. The host still has to authenticate the source and protect the
names, ticket and answers.

The [comparison](../experiments/report_append/RESULTS.md) separates
the cost of displaying extra text from the cost of another interaction.
Keeping positions fixed saves repeated words when opening the alternatives.
It does not establish that people will open them at the right time.
