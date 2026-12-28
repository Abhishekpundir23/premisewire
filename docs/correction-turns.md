# Let an independent correction take the next turn

A support team may have a backlog of reviews for one export when someone
answers a question about another. If either export can be finished first,
the host can give the new answer a turn. If the two exports must be checked
in order, put them in the same dependency group.

## Try the two cases

The [offline example](../examples/correction_turns_demo.py) uses one caller,
one receiver slot and four synthetic replies. Each case checks the actual
decisions against the intended choices.

```sh
export PYTHONPATH=src
python3 -m examples.correction_turns_demo
```

```text
QA saved two East replies followed by two West follow-ups.
Strict order        east-a  east-b  west-a  west-b
Separate exports    west-a  east-a  west-b  east-b
Joint release       east-a  east-b  west-a  west-b
All four choices matched in every review log.
```

Add `--scenario revoked`. East loses permission before service. The demo
exits with status 2. All four rows are still retained when the demo closes
the outbox. Its temporary directory is removed on exit.

## Connect a host

Use the same [fair sender and reviewer](correction-outbox.md) throughout.
Create one `CorrectionTurns` before saving new work. Call `turns.pump(receiver)`
in place of `box.pump(receiver)` on every pass. The host owns the outbox,
receiver and their lifetimes. Saving, retrying a reconciled delivery and
inspecting receipts use the existing outbox APIs.

```python
import premisewire as pw

def delivery_driver(box):
    # These are host records supplied independently of the incoming packets.
    routes = {
        ("qa", "east-a"): pw.CorrectionRoute("east-a", group="east"),
        ("qa", "east-b"): pw.CorrectionRoute("east-b", group="east"),
        ("qa", "west-a"): pw.CorrectionRoute("west-a", group="west", followup=True),
    }
    def route(caller, action):
        return routes[caller, action]

    return pw.CorrectionTurns(box, route, limit=1)
```

- `limit=0` is the ordered driver's default. It keeps per-caller insertion
  order and observes shared dependencies. The original `box.pump` is unchanged.
- `limit=1` or `2` allows up to that many follow-up attempts ahead of
  **each waiting ordinary head**. A caller with six older replies can incur
  the allowance six times. Elapsed time still depends on service and backoff.
- Within a caller only the earliest retained follow-up can advance. It needs
  a ready head, a free caller slot and no earlier retained row sharing its group
  or conversation. The same group and conversation checks apply to the head.
  Groups and conversation names span callers within this outbox.
- An in-flight, uncertain or denied predecessor still holds its place. A
  confirmed predecessor can release the next reply on the same pass.
  An explicitly busy attempt keeps its turn through backoff. A denied
  attempt consumes a turn too. Another caller can still obtain a free slot,
  but a stalled writer can delay service for everyone.

## What the host must know

Keep a stable mapping from each authenticated caller and unique action to
its exact packet, reviewer, conversation, dependency group and follow-up
flag. Retain it through cleanup and restart. Use the same identifier syntax
as the outbox. A dependency group should cover every linked step, including
steps for different callers. Save prerequisites first. If the relationship
is unknown, keep the actions ordered in one group.

The synchronous resolver runs for **every retained row** on each pass,
including pending and held rows. Use a fast local lookup. Missing or invalid
routes, a conversation mismatch, or a changed mapping previously observed
by this driver raise `WireError` before any new offers. Restore the correct
mapping before continuing. A lost process must reload it from the host.
The sender file stores no priority or group information.

A matching conversation cannot establish independence between different
conversations. If a host labels linked exports as separate, a later one
can advance incorrectly. Keep live prerequisite checks in the authorizer
and reviewer as well. Do not use packet content to grant priority or
permission. When order affects the meaning of a result, use the same group
and check that the prerequisite succeeded.

## Recovery

Reconcile uncertain rows with the original reviewer before retrying, as in
[the sender guide](correction-outbox.md#restart-and-reconcile). Reconstruct
the driver with the same routes and policy. Every caller's oldest remaining
row at startup gets the next turn for that caller. This conservative reset
prevents repeated restarts from giving fresh priority over the same head.
The review sequence can differ from the order of receipt collection.
Discard a held row only after resolving any dependencies it protects.

Never alternate drivers, mix in the original pump, or split one dependency
chain across outboxes. Ordering applies only to this driver and these
retained rows. The host remains responsible for actions outside the box.
See the [timing study](../experiments/correction_turns/RESULTS.md) for the
trade-off under sustained traffic.
