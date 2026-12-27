# Show all without sending a second menu

QA asks to correct a midnight map export. The [short menu](correction-choices.md)
offers West and East. When QA chooses **Show all**, both readers keep those
two rows in place and append the remaining active QA assertions in journal
order. Both readers already have the same trusted journal. The protocol
sends the short menu and replies. The host supplies the authenticated
actions separately.

## Try it offline

Run the [two-reader demo](../examples/correction_expansion_demo.py) from
the checkout. Each run simulates a fresh **Show all** action.

```sh
export PYTHONPATH=src
python3 -m examples.correction_expansion_demo
```

```text
Short menu sent (175 bytes).
QA says, "Please correct my midnight map export result."
Which result did you mean?
qa:5 west.midnight West midnight map export passed.
qa:4 !east.midnight East midnight map export failed.
Show all reply sent (136 bytes).
Both readers expanded the list locally. No full menu sent.
qa:2 east.dawn East dawn map export passed.
qa:6 labels.synced Midnight label sync finished.
qa:7 tides.loaded Morning tide data loaded.
None of these
Waiting for QA to choose.
No records changed.
```

The default run ends here. Add arguments to the same command to simulate
a separate, explicit answer.

| Arguments | Result |
| --- | --- |
| `--select qa:2` | The reviewer verifies the dawn export from the appended rows. |
| `--select qa:4` | East remains selectable in its original position. |
| `--none` | The reviewer asks QA to clarify which run they meant. |
| `--select qa:4 --scenario withdrawn` | Withdrawing West invalidates even the East choice. |
| `--select qa:2 --scenario renewed` | A renewed grant invalidates the earlier display. |
| `--none --scenario replay` | The earlier **Show all** reply cannot serve as a final answer. |

The last three exit with status 2 and withhold the answer. No path edits a record.

## Connect two readers

1. Authenticate the writer and the user action. Start with a verified
   `short` menu offering `more: true`. Keep its exact bytes (`menu`) and
   the original `"all"` reply (`more`) from `answer_correction_choices`.
   Each host tracks the active stage and retains the original request.
2. On **each** host call `expand_correction_choices(menu, more, journal,
   request, writer=writer, latest=latest)`. It verifies **Show all** and
   rebuilds the ordered IDs. Save `display = canonical(result).encode()`
   locally. Render verified labels and evidence as plain text from the
   local journal. Keep **None of these** available.
3. Wait for a displayed ID or explicit `None` for clarification. Supply
   that choice independently to both hosts. On the answering host call
   `answer_expanded_choices(display, menu, more, journal, request, selection,
   writer=writer, latest=latest)`. Send the canonical reply bytes privately.
4. On the reviewer call `verify_expanded_choice(reply, display, menu, more,
   journal, request, selection, writer=writer, latest=latest)` using its
   own retained inputs. Withhold failed answers and restart with current
   permission. Retire completed stages to prevent reuse.

The [Node.js reader](../integrations/node/correction-expansion.mjs) exports
`expandCorrectionChoices`, `answerExpandedChoices` and `verifyExpandedChoice`.
Use the same argument order with positional `writer, latest` at the end,
canonical bytes and explicit `null` for clarification.

## What a check covers

Read the live [display grant](correction-choices.md#what-the-host-must-check)
on every synchronous `latest()` call. Each successful check samples it four times,
before and after each view. Both views must agree on journal pin, writer,
grant generation and exact request. The scope must be `correction-choices`.
A later change can invalidate the result.

Each private packet is at most 512 bytes in canonical UTF-8 JSON. The local
`premisewire/correction-expansion/1` display holds `parent`, the digest of
the **Show all** reply, and ordered `choices` within 131,072 bytes. The
`premisewire/expanded-choice/1` reply holds `display`, the digest of that
local display, and `selection`. Digests are lowercase SHA-256 hex over exact
canonical bytes. They bind the steps together. They cannot prove identity,
intent, actual rendering or one-time use. Authorize any edit separately.
