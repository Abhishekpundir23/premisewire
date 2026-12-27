# Which midnight map export did QA mean?

> Please correct my midnight map export result.

The East run failed and the West run passed. Both reports fit the request.
PremiseWire can offer them for review. **QA still needs to choose.**
A verified answer never edits the [journal](journal.md).

## Try the offline conversation

Run the [demo](../examples/correction_choices_demo.py) from the checkout.

```sh
export PYTHONPATH=src
python3 -m examples.correction_choices_demo
```

```text
QA says, "Please correct my midnight map export result."
Which result did you mean?
qa:5 west.midnight West midnight map export passed.
qa:4 !east.midnight East midnight map export failed.
Show all
None of these
No records changed.
```

West appeared first because QA reported it later. Try the same command with
these arguments. Each invocation starts a fresh synthetic conversation.

| Arguments | What happens |
| --- | --- |
| `--select qa:4` | QA picks East for review. |
| `--show-all` | A second menu shows all five active QA reports, oldest first. |
| `--show-all --select qa:2` | QA picks the dawn export from the full menu. |
| `--none` | The reviewer asks which run QA meant. |
| `--select qa:2` | The short menu never offered the dawn export. The check fails. |
| `--select qa:4 --scenario withdrawn` | QA withdrew West after display. Even the East choice is stale. |
| `--select qa:4 --scenario renewed` | A renewed display grant invalidates the old menu. |

The last three exit with status 2. The original display remains visible,
and the demo withholds the answer. Neither menu includes the withdrawn
`qa:1`, its withdrawal `qa:3` or the operations team's `ops:1`.

## Integrate the Python reader

From the checkout, start `PYTHONPATH=src python3` and paste this example.
Enter `all` and then `qa:2`, or `none` on either screen for clarification.

```python
from examples.correction_choices_demo import REQUEST, journal
from premisewire import (
    WireError, answer_correction_choices, canonical, correction_choices,
    verify_correction_choice, verify_correction_choices,
)

current = journal()

def latest():
    # Synthetic host only. Replace with a live permission lookup.
    return dict(pin=current.pin, writer="qa", generation=1, scope="correction-choices")

def ask(view):
    access = dict(writer="qa", view=view, latest=latest)
    menu = canonical(correction_choices(current, REQUEST, **access)).encode()
    shown = verify_correction_choices(menu, current, REQUEST, **access)
    rows = {e.id: e for e in current.events}
    for key in shown["choices"]:
        print(key, rows[key].value, rows[key].evidence)
    if shown["more"]:
        print("all   Show all")
    print("none  None of these")
    key = input("Your choice > ")
    selection = None if key == "none" else key
    args = menu, current, REQUEST, selection
    reply = canonical(answer_correction_choices(*args, **access)).encode()
    return verify_correction_choice(reply, *args, **access)["selection"]

try:
    choice = ask("short")
    if choice == "all":
        choice = ask("all")
    print("Which run did you mean?" if choice is None else f"Review {choice}.")
except WireError:
    print("Could not verify this choice. Reopen the conversation.")
```

## Handle an empty menu in Node.js

An authorized writer with no active reports can still choose **None of
these**. This Node.js 22+ example simulates that explicit answer.

```sh
node --input-type=module <<'JS'
import { Journal } from "./integrations/node/journal.mjs"
import { encodeChallenge } from "./integrations/node/challenge.mjs"
import {
  correctionChoices, verifyCorrectionChoices,
  answerCorrectionChoices, verifyCorrectionChoice
} from "./integrations/node/correction-choices.mjs"

const policy = { name: "atlas", sources: { qa: ["east.midnight"] }, rules: [] }
const current = new Journal({ policy, receiver: "desk" })
const latest = () => ({
  pin: current.pin, writer: "qa", generation: 1, scope: "correction-choices"
})
const request = "Please correct my midnight map export result."
const access = ["qa", "short", latest]
const bytes = value => Buffer.from(encodeChallenge(value))
const menu = bytes(correctionChoices(current, request, ...access))
const shown = verifyCorrectionChoices(menu, current, request, ...access)
console.log(shown.choices, "None of these")
const selection = null
const args = [menu, current, request, selection, ...access]
const reply = bytes(answerCorrectionChoices(...args))
const checked = verifyCorrectionChoice(reply, ...args)
if (checked.selection === null) console.log("Which run did you mean?")
JS
```

## What the host must check

- Authenticate the writer and obtain a separate grant to display all
  their active assertions and evidence, even for the short view.
  [Checking a single proposal](correction-target.md) grants no such access.
  Read the current pin and grant synchronously on every `latest()` call.
  Return exactly the four fields above, or `None` / `null` on revocation.
  Use an integer generation from 1 to 2,147,483,647 and never reuse one
  after renewal. The reader samples the grant before and after recomputation.
- Keep the exact request, writer, view, displayed menu bytes and explicit
  user selection independently of the reply. The request follows the
  evidence text rules, with 1–512 Unicode code points and some nonblank text.
  Use the current local journal for each check. Render evidence as plain
  text only after verification.
- Accept a displayed ID or an explicit `None` / `null` on either view.
  Allow `"all"` only when `more` is true. Ask for another choice after
  verifying a fresh chronological `all` menu or [expanding the original
  menu in place](correction-expansion.md).
- On a failed check, withhold the result and start over with current
  permission. A successful check covers the last read. Later changes can
  still occur. Confirm intent and authorize any write separately.

## Ranking and private packets

The short view shows up to two active assertions by the writer. For each
distinct request term shared with an assertion's literal or evidence,
add `N + 1 - df` points. `N` counts eligible assertions and `df` counts
those containing that term. Extract ASCII letter and digit runs before
lowercasing and removing the [fixed common words](../src/premisewire/correction_choices.py).
Higher scores come first. Newer assertions win ties, including when no
words match. This can miss paraphrases and requests in other languages.
The full view lists every eligible ID in increasing sequence order.

Both packets use canonical UTF-8 JSON without a trailing newline. `H` is
the lowercase SHA-256 hex digest of the canonical bytes.

| Packet | Maximum bytes | Exact fields |
| --- | ---: | --- |
| Menu | 131,072 | `format` = `premisewire/correction-choices/1`, `context` = `H([pin, writer, generation, request])`, `view`, `choices`, `more` |
| Reply | 512 | `format` = `premisewire/correction-choice/1`, `menu` = `H(menu)`, `selection` |

Keep both packets private. They reveal IDs and activity. The digests
cannot authenticate the sender or prevent guessing a short request.
