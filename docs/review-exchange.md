# Check a review between independent agents

A build agent sends a release review to Mira's assistant. Both keep their own history of the same jobs. While the message waits, a build may rerun, a permission may change or Mira may see another ticket. Her assistant needs to know two things. Did the original message arrive? Do both sides still agree that it can open the report?

Use `ReviewExchange` when **both desks must agree**. Each desk needs the original evidence, review definitions and its own trusted permissions. The offer carries a commitment to a particular report. It cannot reconstruct missing evidence. If only the receiving desk's policy matters, use a [local lookup](review-refs.md). If both workers share a database, use [local delivery](review-delivery.md).

## Try a lost reply and a correction

From the checkout on macOS or Linux with Python 3.11 or newer, run the [pipe example](../examples/exchange_pipe.py). It creates two independent SQLite desks, each with its own files and random review tickets. The host passes serialized messages between separate CLI processes. It sends no messages outside the machine.

```sh
PYTHONPATH=src python3 -m examples.exchange_pipe
```

The first receipt is lost. Retrying the offer returns the same receipt. The first read returns Brief's change to `supported` and Audit's receipt change to `false`. Both describe earlier observations. During the next read, the host delivers a withdrawal while the producer's previous confirmation is still in flight. The receiver withholds both values and can still produce the arrival receipt.

**A confirmation can go stale in transit.** In the [15-schedule study](../experiments/exchange/RESULTS.md), one of 30 reads returned a report after a producer-side correction. An authenticated withdrawal that committed before the receiver's last check prevented the disclosure in that replay. A later withdrawal blocked subsequent reads. It could not retract the first answer.

## Python example

This example uses a direct function call to simulate an authenticated connection. In an application, send the probe to the already selected producer for that task. Bind its response to that connection. Set a deadline and withhold the report if the call fails.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _write_case
from premisewire import WireError, canonical
from premisewire.review_exchange import (
    ReviewExchange, verify_exchange_receipt, withdraw_exchange_offer,
)

def local_desk(root):
    host, _ = _write_case(root, "mira")
    desk = ReviewExchange(
        host["database"], case_id="reviewtool", reviewer="mira",
        sender="build", recipient="desk", task="job-7",
    )
    inputs = {k: host[k] for k in ("expected", "feed", "pending", "packets")}
    inputs["slots"] = [{"id": "brief", "field": "status"}]
    return desk, inputs

with TemporaryDirectory() as tmp:
    source, left = local_desk(Path(tmp) / "producer")
    target, right = local_desk(Path(tmp) / "recipient")
    request = "report-7"
    artifact = source.offer(request, encoding="a2a", **left)
    original = canonical(artifact).encode()

    def confirm(probe):
        return source.confirm(request, probe, **left)

    target.accept(request, original, encoding="a2a", confirm=confirm, **right)
    receipt = target.receipt(request)
    assert verify_exchange_receipt(original, receipt, encoding="a2a")
    cells = target.read(request, confirm=confirm, **right)
    assert cells[0]["after"] == "supported"

    notice = withdraw_exchange_offer(original, encoding="a2a")
    ack = target.withdraw(request, notice)
    assert source.verify_withdrawal(request, original, ack, encoding="a2a")
    assert target.receipt(request) == receipt
    try:
        target.read(request, confirm=confirm, **right)
    except WireError:
        pass
    else:
        raise AssertionError("withdrawn report opened")
```

A [Node.js producer](../integrations/node/README.md#offer-a-review-to-an-independent-recipient) can create the same offers and answer Python probes. The [optional SDK example](../integrations/a2a/README.md) exercises a completed A2A task through the official Python SDK and checks its expected task and context before accepting the artifact.

## Operating contract

1. **Provision both desks.** Use separate trusted local v2 review databases. Each host authenticates its peer and reviewer, selects the case, task, request, ordered fields and files and obtains its own expected publication from a trusted source. Deliver new builds, grant changes and review confirmations to each local authority. A copied file or a message from the model cannot supply these permissions.
2. **Save the original offer.** A Python producer can use [ReviewOutbox.issue](review-outbox.md) to register withdrawals automatically. A host handling that responsibility itself calls `offer` and retains the bytes, route and request in its own durable job record before transmission. Use a unique request across the receiving database. The two encodings represent the same offer. Never replace the saved offer with a regenerated one on retry. A changed review needs a new request.
3. **Accept once.** The recipient checks all of its selected review evidence, generates a random probe and calls the producer. The producer checks its own current review, including its own tickets. The recipient compares the response with the expected offer, nonce and locally computed agreement. It rechecks all bound tickets, the publication and withdrawals in the SQLite transaction that records the arrival. Network and file reads occur outside this write transaction.
4. **Close a lost reply.** A duplicate of a committed offer on the original route returns its historical receipt even if the producer is unreachable. `receipt` needs only local routing and the database. Close the sender's job only after verifying a reply from the authenticated recipient against the saved offer. An arrival means one local record. It does not acknowledge a display or an external effect.
5. **Check again at use.** `read` alone returns cells. It verifies the original recipient tickets, asks for a fresh producer confirmation and takes a final recipient snapshot. Treat any exception, timeout or missing data as an unavailable report. Never serve a cached answer on failure. A local record cannot establish whether an uncommunicated remote correction occurred after the last observation.
6. **Withdraw explicitly.** Send a notice derived from the original offer over an authenticated control channel. A recipient can record the withdrawal before it ever sees the offer. Retry the same notice until `verify_withdrawal` succeeds for the intended request and route. A withdrawal for one offer leaves unrelated offers alone. For a changed grant, update the underlying authority as well. Other outstanding offers may also need withdrawal.

The receiver stores the request and digests in `review_exchanges` and `review_withdrawals`. Retain both tables across restarts. Protect the database, backups and host configuration against substitution and rollback. There is no automatic expiry or garbage collection. Plain `ReviewExchange.offer` leaves sender recovery to the host. Losing this history can revive a withdrawn offer or allow a duplicate. Stable IDs can link retries. Treat hashes and control messages as private metadata. Anyone with the inputs can compute them. **The application must authenticate both channels.**

## Wire format

The core consumes an offer object or a single [A2A 1.0 Artifact](https://a2a-protocol.org/latest/specification/#417-artifact). The application chooses `encoding="json"` (default) or `encoding="a2a"`. It handles task discovery, transport, version negotiation and authentication separately. The A2A profile requires a matching `artifactId` and exactly one part with `mediaType` set to `application/json` and `data` equal to the plain offer. Other fields and parts are refused. Those restrictions are specific to this application.

Each application message is a JSON object of at most 4,096 UTF-8 bytes. Key order and JSON whitespace may vary. Use original bytes across trust boundaries to detect duplicate keys. A pre-parsed dictionary may have already lost that information. Peer, reviewer, case and request IDs match `[a-z][a-z0-9_-]{0,47}`. The two peer IDs must differ. Task IDs match `[a-zA-Z0-9_.:-]{1,128}`. The host can map a provider's opaque task ID into this namespace. Bind the original provider ID and context independently.

| Message | Exact `format` | Other fields |
| --- | --- | --- |
| Offer | `premisewire/review-offer/1` | `id` |
| Probe | `premisewire/review-probe/1` | `id`, `nonce` |
| Confirmation | `premisewire/review-confirmation/1` | `id`, `nonce`, `review` |
| Arrival | `premisewire/review-received/1` | `id` |
| Withdrawal | `premisewire/review-withdrawal/1` | `id` |
| Withdrawal acknowledgement | `premisewire/review-withdrawn/1` | `id` bound to the request, route and offer |

All additional fields are 64 lowercase hex digits. The nonce is newly sampled for each live check. Let `H` be SHA-256 of the project's compact, sorted-key UTF-8 JSON. `peerFields` stands for the three elements sender, recipient and task in that order. The dots below expand these elements into the containing array. The ordered IDs and verified cause packets cover the entire bound queue, including unselected tickets. Cells follow the host's slot order.

```text
review  = H(["premisewire/review-agreement/1", ...peerFields, request,
             case, reviewer, expected, orderedNoteIDs, verifiedPackets, cells])
offerID = H(["premisewire/review-source/1", review, producerPending])
local   = H(["premisewire/review-recipient/1", review, recipientPending])
scope   = H(["premisewire/review-route/1", ...peerFields, case, reviewer])
ackID   = H(["premisewire/review-withdrawn/1", request, scope, offerID])
```

The offer ID is reused through withdrawal. Only the withdrawal acknowledgement uses `ackID`. It detects a notice recorded on the wrong route or request, including before any offer arrives. Both desks can compute the same `review` despite different random tickets. Reissuing even a neighboring ticket changes the respective local binding. Neither side needs to send the other's desk a ticket, a file path or an answer value.

## CLI framing

Run `python3 -m premisewire exchange --help` with `PYTHONPATH=src`. See [the complete host relay](../examples/exchange_pipe.py) for argument lists, deadlines and return-code handling.

| Operation | Host behavior |
| --- | --- |
| `offer` and `confirm` | Provide local selection and evidence. `confirm --probe -` reads one probe from standard input through EOF. |
| `accept --offer FILE` and `read` | For a live check, the first stdout line is a probe. Relay it to the producer and return one compact confirmation line on stdin. A successful final line contains an arrival or an array of cells. A previously committed offer can return its receipt immediately without a probe. |
| `receipt` and `verify` | Recover a historical receipt. Match it using `verify --offer FILE --receipt -` and the original encoding. |
| `notice`, `withdraw` and `verify-withdrawal` | Generate a notice from the pinned offer, record it with `withdraw --notice -` and check the reply against the producer route with `verify-withdrawal --offer FILE --receipt -`. |

Check the message type and final exit status. A failed live check can have emitted a probe before exiting with code 2. A probe is never a successful result. The host owns pipe timeouts and connection cleanup.

The [Node.js recipient guide](review-receiver.md) covers a Python producer and independent Node.js readers, including recovery of arrivals and withdrawals across worker restarts.
