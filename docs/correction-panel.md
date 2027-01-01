# Show only authorized sections

A desk checks four exports. East and West can stand alone. North and
South must be seen together because their totals are reconciled as a
pair. When access to South expires, the host authorizes East and West
together for the next display. It opens neither North nor South.

## Try the example

Run the [local example](../examples/correction_panel_demo.py) from the
project root. It creates fictional approvals in a temporary directory.

```sh
export PYTHONPATH=src
python3 -m examples.correction_panel_demo
```

```text
east.pass supported    west.pass supported
Audit published a report. The desk requested a fresh panel.
east.pass conflict    west.pass supported
```

Add `--scenario changed` to withdraw East access while opening West.
The command writes `Current correction panel unavailable.` to standard
error and exits with code 2. It prints no answers. The host must make
a new decision before requesting another display.

## Define the layout and permissions separately

The host owns the ordered layout of sections. In Python, use a tuple of
nonempty tuples containing **1–32 distinct approval digests in total**.
Each digest is the lowercase hexadecimal SHA-256 of the original approved
canonical edit bytes. Keep the layout independent of the incoming packet.

- Use one section containing every digest if the entire dashboard must
  be read together. The original [strict group](correction-group.md)
  is also suitable for this case.
- Put interdependent claims in one section. If one is denied, omit
  that whole section before requesting any answer.
- Give each claim its own section only when each is independently
  meaningful and authorized.

The synchronous `latest()` must return a complete
[group permission snapshot](correction-group.md#supply-a-coherent-permission-check)
for exactly the selected rows, in layout order. Omit sections entirely.
A partial section, an unknown digest, a duplicate, a reordered choice
or an empty decision fails before the first lookup. Return `None` to
deny the request. A permission check must reflect one coherent decision
about the selected edits and the current publication.

Here is an adapter for an authenticated host. Its `snapshot()` supplies
the desk publication pin and a stable mapping from permitted digests to
complete grant records. The caller owns these inputs and the layout.
The application must separately authorize the host to access any
underlying evidence it needs.

```python
from contextlib import ExitStack

import premisewire as pw


def display(sections, current, snapshot, load_approval):
    def latest():
        pin, allowed = snapshot()
        grants = []
        for section in sections:
            if all(key in allowed for key in section):
                grants.extend(allowed[key] for key in section)
        if not grants:
            return None
        return dict(scope="correction-group", receiver="desk", pin=pin, grants=grants)

    with ExitStack() as stack:
        def resolve(key):
            approval = load_approval(key)
            return stack.enter_context(pw.prepare_correction(**approval))

        panel = pw.correction_panel(sections, current, latest=latest, resolve=resolve)
        return pw.canonical(panel).encode()
```

For repeated requests, `resolve(digest)` may return an already active
[prepared reader](prepared-correction.md) on its owning thread. Resolve
only from trusted approval records. The host owns their lifetime. Never
use the peer's packet as a directory of approvals to open.

## Compute or verify a panel

All three calls take `latest=` and `resolve=` as keyword arguments.

| Python call | Behavior |
| --- | --- |
| `correction_panel(sections, current, ...)` | Read from a current checked journal |
| `refresh_correction_panel(sections, store, ..., fetch=fetch)` | Catch up once using the [group recovery rules](correction-group.md#recover-a-missing-report) |
| `verify_correction_panel(packet, sections, current, ...)` | Verify canonical UTF-8 bytes against the recipient's independent layout, choice and evidence |

The first host sample authorizes the exact selection. After resolving
those readers, the strict group checks the decision again before reading
and once more before returning. A fetch adds a check before saving the
delivery. A changed publication, grant generation or selection withholds
the full response. A final refusal may follow a valid store update.
Handle `pw.WireError` by suppressing the result. Do not automatically
request a smaller selection on failure.

The result is one ordinary `premisewire/correction-group/1` dictionary.
There is no section list, hidden position, placeholder or denied row
count in the message. A [Node.js recipient](../integrations/node/README.md#verify-a-correction-panel)
can verify it against its own inputs. A recipient that expects a
particular set must check that exact set. Do not pass the layout or the
full journal to someone authorized only to see a displayed summary.

## Coordinate actual display

The API cannot detect a change after its last sample. When display and
revocation must be ordered together, hold a host lock shared by publication,
permission changes and display, or compare the original decision and release
the bytes in one host transaction. Do not stream rows while checking.
A shortened response or its timing can still reveal that circumstances
changed. Permissions for two edits of the same claim also need to account
for the current counts that each answer discloses.

See the [measured availability and cost](../experiments/correction_panel/RESULTS.md)
for the tradeoff between complete sections and independent answers.

For a question about a single independently meaningful claim, offer
[a report menu](report-menu.md) and confirm the name before displaying
its current status.
