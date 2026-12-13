# When a service loses the acknowledgement

The sender has saved a review decision. The recipient might never see it, might commit it twice, or might learn about a correction while the message travels. We tested [the handoff protocol](handoff.md) and five controls on the same fixed schedules.

**With both services informed, PremiseWire and a conventional two-sided check each saved all 10 eligible decisions once, with no stale or blocked writes.** When the recipient missed a correction during transit, every method saved one decision that had already lost support.

## Synchronized evidence

The [experiment](../experiments/handoff.py) uses two temporary SQLite files per method and schedule. Only the saved recipient record counts as an effect. An observer counts committed writes separately from packets and acknowledgements. The 13 schedules are paired examples, not estimates of real failure rates.

| Method | Notices sent | Stale sends | Blocked sends | Recipient writes | Duplicate writes | Stale writes | Blocked writes | Missed eligible / 10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Send once | 12 | 2 | 1 | 10 | 0 | 3 | 2 | 5 |
| Retry blindly | 19 | 3 | 1 | 17 | 4 | 4 | 2 | 2 |
| Retry with a unique key | 19 | 3 | 1 | 13 | 0 | 3 | 2 | 2 |
| Unique key and recipient check | 22 | 4 | 1 | 10 | 0 | 0 | 0 | 0 |
| Unique key and checks at both ends | 17 | 0 | 0 | 10 | 0 | 0 | 0 | 0 |
| PremiseWire | 17 | 0 | 0 | 10 | 0 | 0 | 0 | 0 |

Stale means the relevant active observations changed. Blocked means a required source is unavailable. Count each at the moment of sending or writing. A packet sent while current may be stale on arrival. Some duplicate writes are also stale. A missed eligible case has no valid recipient effect by the end. Sending once left three eligible cases entirely unwritten and two with only a blocked write. Three committed effects also lacked confirmation at the sender.

Checking only at the recipient avoided stale effects, but emitted four stale notices. Three went out after the recommendation lost support. The other cited replaced evidence with an unchanged action. The recipient-only strategy also sent one blocked notice. Checking both ends avoided these five transmissions. A read-only lookup recovered the acknowledgement for a decision saved before support disappeared. Counts omit lookup and response traffic, so they do not establish a bandwidth advantage.

### The schedules

| Interruption or update | Expected saved records per case | PremiseWire sends per case |
| --- | ---: | ---: |
| Normal, restart before send, or unrelated change | 1 | 1 |
| Recipient rollback, dropped acknowledgement, or sender rollback while confirming | 1 | 2 |
| Lost first packet followed by two competing retry workers | 1 | 3 |
| Support lost while queued, or changed evidence with the same action | 0 | 0 |
| Support lost during transit | 0 | 1 |
| Commit first, then lost acknowledgement and withdrawal of support | 1 | 1 |
| Outage while queued, then recovery | 1 | 1 |
| Outage during transit, then recovery | 1 | 2 |

The controls use one shared SQL implementation with selectable retry, uniqueness and freshness checks. The strongest comparator knows the coordinator's dependency graph and compares active event IDs in a trusted append-only history. It matched PremiseWire **case by case**. The evidence supports using both checks and durable deduplication. It does not establish a unique accuracy advantage for a language over a well-designed application.

## A correction the recipient cannot see

In a separate schedule, the sender emitted a current message, then learned that a build had failed. The desk had not learned about the failure when it applied the packet. **All six methods recorded the stale effect.** The desk later caught up. Its historical completion was still present. Freshness at one database cannot guarantee agreement with a newer, unseen checkpoint elsewhere.

A host that needs a stronger boundary must arrange an independent current checkpoint or shared ordering authority and decide when to wait. The next [roadmap experiment](../ROADMAP.md) will measure the resulting delays and unnecessary holds.

## Reproduce the checks

```sh
PYTHONPATH=src python3 -m experiments.handoff --details
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_handoff*.py' -v
PYTHONPATH=src python3 -m examples.handoff_demo > handoff.html
```

The comparison restarts with fresh connections and discards messages in memory. Transaction interruptions force rollback. Additional [process tests](../tests/test_handoff_process.py) terminate workers before and after sender, recipient and acknowledgement commits. They race receipt against another worker, a correction and explicit replacement. Only one recipient effect or one permanent retirement can win. [Wire checks](../tests/test_handoff_node.py) exercise Python and Node.js against the same canonical notices and terminal responses.

The interactive replay uses a separate release desk example. Build 29 fails and calls for withdrawal. Build 30 passes and requires a new review. Make the desk learn about that change late to see how a locally current message becomes globally obsolete. The study and demo are offline. Neither tests remote authentication, external actions or customer workloads.
