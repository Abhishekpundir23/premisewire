# Show several approved corrections together

An assistant follows the East and West exports. QA corrected both
reports to passed. Audit then found a problem with East. The dashboard
needs both answers from the same publication and a current permission
for each one. A group returns **all the answers together or none**.

## Try it offline

The [example](../examples/correction_group_demo.py) creates fictional
reports and approvals in temporary local databases.

```sh
export PYTHONPATH=src
python3 -m examples.correction_group_demo
```

```text
east.pass supported    west.pass supported
Audit published a report. The dashboard missed the delivery.
east.pass conflict    west.pass supported
Journal updates fetched    1
West access renewed. The previous group was rejected.
east.pass conflict    west.pass supported
```

Add `--scenario revoked` to withdraw access to West. The final request
returns code 2 and withholds both rows. To show a separately authorized
East panel, make a fresh request using its own approval and grant.

## Open a dashboard

Use a tuple of 1–32 active [prepared readers](prepared-correction.md)
in the order chosen by the host. Each approval must be distinct.
Multiple approvals can concern the same claim. Their historical
verdicts can differ even though the current counts match.

```python
from contextlib import ExitStack

import premisewire as pw


def dashboard(approvals, store, latest, fetch):
    with ExitStack() as stack:
        readers = tuple(
            stack.enter_context(pw.prepare_correction(**approval))
            for approval in approvals
        )
        group = pw.refresh_correction_group(readers, store, latest=latest, fetch=fetch)
        return pw.canonical(group).encode()
```

For repeated requests, keep the stack open on one thread and process.
Do not overlap calls on the same readers. Close and prepare them again
when the trusted approvals change or the process restarts. Handle
`pw.WireError` at the display boundary. Discard the whole result on
failure and recheck access before retrying.

| Python call | Input and result |
| --- | --- |
| `correction_group(readers, current, latest=latest)` | Compute from one checked journal that is already current |
| `refresh_correction_group(readers, store, latest=latest, fetch=fetch)` | Recover at most one missing suffix for all approvals in a local receiving store |
| `verify_correction_group(packet, readers, current, latest=latest)` | Recompute against independent inputs and compare the exact canonical bytes |

Every operation returns a new dictionary with `format` set to
`premisewire/correction-group/1`, one `receiver`, one `pin` and an ordered
`answers` list. Each entry is an ordinary [current answer](correction-answer.md)
at that exact pin. For exchange, use canonical UTF-8 bytes up to 32,768
bytes. A peer uses its own trusted approvals and access state. See the
[Node.js verifier](../integrations/node/README.md#verify-a-correction-group).

## Supply a coherent permission check

The authenticated host implements a synchronous, zero-argument
`latest()`. Return `None` to deny the group, or a fresh dictionary with
exactly these four fields.

| Field | Required value |
| --- | --- |
| `scope` | `correction-group` |
| `receiver` | The authorized journal receiver |
| `pin` | The latest trusted publication pin for that receiver |
| `grants` | A list of grants for the exact approved edits in the requested order |

Each grant has exactly the following fields.

| Field | Meaning |
| --- | --- |
| `correction` | Lowercase hexadecimal SHA-256 of the original approved canonical edit bytes |
| `goal` | The positive claim covered by the approval |
| `after` | The trusted journal pin immediately after this edit |
| `generation` | Current display permission number, from 1 through 2,147,483,647 |

Obtain these values from the host's own approval and access records.
Change the generation whenever access changes. The generation used
to approve the original write stays fixed. A matching digest alone
cannot establish permission.

Read the publication and all selected permissions **as one decision**.
For instance, a local host can serialize both publishing and permission
changes with the same lock used to read the grant. A sequence of
uncoordinated per-row reads can miss a revocation of an earlier row.
The example has a single synchronous owner. For multiple services,
establish a consistent host snapshot before using this interface.

The reader samples the group before work and before returning it. Both
samples must agree. A changed publication, renewed grant or closed reader
withholds the entire result. These checks cannot cover a change after the
last sample. If display must be coordinated with revocation, the host
must order the actual display and permission changes together.

## Recover a missing report

Start the store with a journal containing every approved closing pin.
Authorize retrieval and storage of the **whole journal** separately.
A suffix may include reports outside this dashboard. Use a trusted
`fetch(saved_pin, target_pin)` such as a [local observer](replica-observer.md)
for an authorized source. It must return one complete update for those
exact boundaries.

No store write transaction spans the fetch. The group checks access
again before applying the update. A final refusal may follow a successful
save. Keep the journal and request a fresh decision. Avoid falling back
to an old display.

In the [one-CPU study](../experiments/correction_group/RESULTS.md),
sharing a receiving journal helped most with larger panels. A single
denial also hid up to 31 independently available results. Group only
the claims that need a common decision.

If some sections are independently useful, the host can choose
[complete authorized sections](correction-panel.md) before the first
lookup. This uses the same group format and leaves strict groups unchanged.
