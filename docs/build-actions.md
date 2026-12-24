# Check a suggested next step after a build correction

Both desks saw the build pass. At first, QA and release agreed they saved
Build before Unit. Release then corrected its log. It saved both jobs
together. The verdict still matches, but the histories differ. A reviewer
who suggests keeping the old comparison would hide that difference.

The [demo](../examples/build_actions_demo.py) checks suggestions against
a [reopened review](build-reopen.md). It uses synthetic SQLite journals
in a temporary directory. It needs neither a model nor a network connection.
Run it from a checkout with PremiseWire installed.

## Try a suggestion

```sh
python3 -m examples.build_actions_demo --scenario corrected --proposal B
```

```text
A keep  B replace  C first  D plan  E hold  F read
Review status is replaced.
The save history comparison is different.
Checked advice is replace. No action was taken.
```

Try keeping the superseded comparison or requesting an immediate archive
read. Each command below should print `Blocked` to stderr, leave stdout
empty and exit with code 2.

```sh
python3 -m examples.build_actions_demo --scenario corrected --proposal A
python3 -m examples.build_actions_demo --scenario corrected --proposal F
```

Omit `--proposal` to have the host choose directly. The first command
below shows why a correction at QA requires a new plan. The second shows
that without release permission the host withholds its finding. The third
moves `replace` to A by rotating the menu one place to the left.

```sh
python3 -m examples.build_actions_demo --scenario first
python3 -m examples.build_actions_demo --scenario withdrawn-second
python3 -m examples.build_actions_demo --scenario corrected --rotation 1 --proposal A
```

## Catch a change while the menu is open

Suppose release renews its permission between displaying the menu and
checking the proposed letter. The latest answer still supports `keep`.
The original menu carries the old approval generation through its refresh
digest. Check it against the live journals with `--stale`. The first
command succeeds with a fresh menu. The next two should exit 2, even
though each letter would be correct on a fresh menu.

```sh
python3 -m examples.build_actions_demo --scenario renewed --proposal A
python3 -m examples.build_actions_demo --scenario renewed --stale --proposal A
python3 -m examples.build_actions_demo --scenario corrected --stale --proposal B
```

## Interpret the advice

| Option | When the host accepts it | Reviewer guidance |
| --- | --- | --- |
| `keep` | Both answers remain current. | Use the freshly checked comparison, preserving any uncertainty. |
| `replace` | The second answer changed under a valid approval. | Use the replacement. In the `gap` example the comparison becomes uncertain. |
| `first` | A corrected first answer settles the comparison by itself. | Use only that answer and retire the old plan. |
| `plan` | The first answer changed and supplies a relation, but the comparison remains open. | Prepare a new question and seek fresh permission. |
| `hold` | The host has no supported next finding or question. | Withhold the comparison. Resolve missing evidence, changed captures or permissions before retrying. |
| `read` | Never. | The menu cannot authorize another archive lookup using the old plan. |

The scenario named `first` changes QA's answer. In this two-job example,
the correction leaves three possible release histories, so the advice
is `plan`. A supported `hold` is also a successful check. A rejected
proposal yields no advice at all.

## Integrate the check

Supply the approved paths, accepted review packets, polls, trusted
context, protected bookmark and a function that
[reads both approvals afresh](build-reopen.md#protect-both-permissions).
Keep the menu and rotation in the host. Give the proposer only the
permitted facts and labeled options.

```python
from premisewire import (
    build_action_menu_journals,
    canonical,
    check_build_action_journals,
    recommend_build_action_journals,
)

inputs = (journal, next_journal, answer, plan, first, explanation, left, right)
checks = dict(expected=context, bookmark=bookmark, authority=read_approvals, rotation=0)
menu = build_action_menu_journals(*inputs, **checks)
data = canonical(menu).encode()
```

Choose one path before requesting a suggestion.

- For a host-only decision, call
  `recommend_build_action_journals(data, *inputs, **checks)`.
- For an external suggestion, pass the exact letter to
  `check_build_action_journals(data, proposal, *inputs, **checks)`.
  Accept one uppercase ASCII letter from A through F. Treat missing or
  malformed output as a refusal. Never switch to the host script on error.

A rotation from 0 through 5 shifts the options left by that many places.
Keep the same rotation throughout a check. The host compares the exact
canonical menu bytes against a fresh review. The proposal checker can
reject a forbidden read or malformed letter before querying any journal.
Creating the menu itself uses the authorized review reads.

On `WireError`, withhold the advice. Start with a new menu if the review
has changed. A checked decision names an action and the menu digest.
It neither performs the action nor grants permission to release a build.
Keep the packets private and recheck before use.

### Exchange a menu between readers

For callback-based access, use Python's `build_action_menu`,
`verify_build_action_menu`, `recommend_build_action` and
`check_build_action` with the same arguments as `refresh_build_followup`.
The [Node.js reader](../integrations/node/build-actions.mjs) exports
`buildActionMenu`, `verifyBuildActionMenu`, `recommendBuildAction` and
`checkBuildAction` with the arguments of `refreshBuildFollowup`. Prepend
the menu bytes for verification or recommendation. Prepend the menu
bytes and letter for proposal checking. Supply the optional rotation as
a keyword in Python and a final argument in JavaScript.

Send the exact canonical UTF-8 bytes without a trailing newline. A
`premisewire/build-action-menu/1` packet is limited to 4,096 bytes.
Its `refresh` is the lowercase SHA-256 hex digest of the full canonical
refresh. Its `options` give the six actions in letter order. Its `facts`
separate the original comparison from the new evidence.

- `jobs` counts required jobs. `verdict` and `saved` compare the original
  outcomes and save histories, respectively.
- `status` comes from reopening the review. `first` gives a revised first
  relation after a correction. `second` gives a current second relation.
  Absent or unknown relations are null.
- `evidence` gives the checked comparison from the current second answer
  or the revised first answer. A checked gap can yield `uncertain`.
  When neither answer is available, the field is null.

A `premisewire/build-action/1` decision holds the canonical menu's
digest in `menu` and the checked option name in `action`. The digest
links the packets. Trust comes from the receiver repeating the check
with independently supplied inputs.
