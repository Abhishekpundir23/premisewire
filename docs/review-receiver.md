# Receive a Python review in Node.js

The release agent wants to display two changes to Mira. The build agent sends an offer referring to the report. Each agent keeps its own evidence, permissions, tickets and SQLite file. The release agent reconstructs the fields locally and asks the build agent to confirm that they still agree.

## Try an interruption

Run from the checkout on macOS or Linux with Python 3.11–3.14 and Node.js with `node:sqlite`. The examples have been tested with Node.js 22.18.0 and 26.5.0.

```sh
PYTHONPATH=src python3 -m examples.receiver_pipe
PYTHONPATH=src python3 -m examples.recipient_demo > recipients.html
```

The [Python producer](../examples/receiver_pipe.py) starts a fresh [Node worker](../examples/receiver_pipe.mjs) for each operation. The first read verifies both fields. During the second read the producer prepares its confirmation, revokes access and delivers a withdrawal first. The worker withholds the report. A retry recovers the same withdrawal acknowledgement and the original arrival receipt.

Open `recipients.html` and compare **Withdrawal during a read** with **Late withdrawal**. Both start with the same confirmation. If the recipient checks its desk before the notice arrives, the first read can still return a stale report. [See the 12 schedules and results](../experiments/recipients/RESULTS.md).

## Connect a recipient

Import from [review-receiver.mjs](../integrations/node/review-receiver.mjs). The authenticated host chooses the following inputs locally.

| Input | Meaning |
| --- | --- |
| `request` | Stable request ID, unique in this recipient database. Use a new ID for a replacement. |
| `route` | An object containing exactly `sender`, `recipient`, `task`, `caseId`, `reviewer` and `database`. The last is the path to this recipient’s existing v2 SQLite desk. |
| `host` | All route fields plus `expected` (trusted publication digest) and `feed`, `pending`, `packets` (local paths). Both desks need the same ordered review and selected fields. They issue their own tickets. |
| `slots` | An ordered list of fields such as `[{ id: 'brief', field: 'status' }, { id: 'audit', field: 'receipt_current' }]`. |
| `confirm` | A function that forwards the probe to the authenticated producer for this request and returns the confirmation or a promise for it. Set a deadline in the host and reject on failure. |

Use the same [desk preparation](review-exchange.md) as the Python recipient. The checkout supplies the Node modules separately from the Python wheel.

| Call | Result |
| --- | --- |
| `await acceptReview(request, offer, slots, host, confirm, 'a2a')` | A committed arrival receipt. Omit the last argument for plain JSON. An exact retry can recover the receipt with just the route and original offer, even if the producer is offline. |
| `await readReview(request, slots, host, confirm)` | Ordered cells with `id`, `field`, `revision`, `after` and `now`. Each read needs a new confirmation. The host must authorize the viewer before showing any fields. |
| `withdrawReview(request, notice, route)` | A durable acknowledgement. Apply an authenticated notice even before the offer arrives. A repeat produces the same reply. |
| `reviewReceipt(request, route)` | Historical evidence of arrival, still available after withdrawal. It grants no access to the fields. |

For an exact retry keep the positional arguments, for example `await acceptReview(request, offer, undefined, route, undefined, 'a2a')`. This form fails if no matching arrival was committed. A withdrawal or receipt lookup also accepts the full host. Handle a refusal by withholding the report. Never substitute a cached answer.

## Operate the handoff

1. Authenticate both peers and bind the request and task **outside the message**. Pass original UTF-8 bytes or text up to 4,096 bytes. Reject duplicate keys before handing in decoded objects. Only the offer uses the optional single-artifact A2A wrapper. The example uses local pipes to simulate delivery.
2. Route every probe to the producer’s current `ReviewExchange.confirm` or [Node producer](../integrations/node/README.md#offer-a-review-to-an-independent-recipient). The receiver supplies a fresh nonce and checks the returned agreement. Neither a nonce nor a digest identifies a peer. The callback runs outside SQLite transactions. File checks and SQLite calls themselves are synchronous.
3. Dispatch [queued withdrawals](review-outbox.md) independently of pending probes. Verify each acknowledgement against the original request, offer and route. A notice sent to another task can be acknowledged there while the intended report remains readable. Keep retrying the intended task until its reply verifies.
4. To resume on another worker, use the same protected local recipient database, route, request and review inputs. Python and Node share arrival and withdrawal rows. Keep SQLite sidecar files with the database. Node opens the existing file with write access for recovery. Python retries opening a read snapshot after SQLite reports an interrupted rollback that needs write access. Ordinary Python reads remain read-only.

The [forced exit tests](../tests/test_review_receiver_workers.py) cover process death around local commits. They do not simulate disk loss or a distributed transaction. The last local check can see withdrawals committed before its snapshot. A producer change after confirmation can escape that check until the notice arrives. For a consequential external action, require the responsible authority to validate and commit the action itself.
