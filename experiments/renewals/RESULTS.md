# Can two agents check a review again with less evidence?

**Across 11 scripted updates, sending changed jobs cut evidence from 27,698 bytes to 9,870 compared with sending every new capture.** Both approaches took 23 responses and made the same decisions as replaying the entire history. Each produced eight new reports and withheld three.

The smaller message saves bandwidth. Both agents still rebuild the evidence, check their own permissions and retire the old offer.

## What the reviewer sees

At revision 1, Build has passed and Tests is running. At revision 2, both have passed while optional documentation is still building. The pending report records a historical fact, **the selected verdict changed to supported at revision 2**. Its `now` field stays `unverified`. A later failure makes checking the live build urgent. The historical statement remains true.

The [desk simulation](desks.py) starts every trial with one committed arrival and a successful read. A build agent and a release agent have separate local databases, permissions, tickets and evidence files. Both receive an update from the collector, independently restore the exact history and invalidate their earlier tickets. The [outbox](../../docs/review-outbox.md) queues the original offer for withdrawal. A new request can proceed after both desks check the report and the withdrawal is acknowledged. Acceptance and reading each require a new producer confirmation. The original receipt remains available, and the original request cannot reopen the answer.

Each desk also asks whether a reviewer who saw revision 2 should revisit the **live verdict**. The second policy asks the same question including the original job receipt. These follow-ups are separate from sending a historical report.

| Update | Verdict alone | Verdict and receipt | Historical report |
| --- | --- | --- | --- |
| Workflow completes with identical required jobs | Retain | Retain | Renew |
| New attempt passes with new job IDs | Retain | Ask | Renew |
| Tests fail | Ask | Ask | Renew |
| Tests fail and recover before the next read | Ask | Ask | Renew |
| Collector unavailable | Wait | Wait | Hold |
| Same evidence returns after a gap | Ask | Ask | Renew |
| Build desk revokes access | Deny | Deny | Hold |
| Release desk revokes access | Deny | Deny | Hold |
| Release desk cache disagrees with the acknowledged history | Retain | Retain | Renew after recovery |
| Withdrawal acknowledgement lost | Retain | Retain | Renew after retry |
| Partial rerun omits Build | Ask | Ask | Renew |

The [fixtures](cases.py) specify the expected decisions up front. A separate scorer reads the required jobs directly. In the recovery case the sequence is supported → refuted → supported. Omitting the failure fails the authorized history check. In the partial rerun, Build's missing record makes the current verdict unknown. In the outage case the host waits for a new observation before considering a replacement.

## What crossed the local boundary

| Approach | Evidence responses | Evidence bytes | Control bytes | Total bytes | Repeated job rows | Renewed | Held | Stale reliance |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Full history](../../docs/observer.md) | 22 | 61,270 | 11,852 | 73,122 | 112 | 8 | 3 | 0 |
| [New captures](../../docs/feed-delta.md) | 23 | 27,698 | 11,852 | 39,550 | 30 | 8 | 3 | 0 |
| [Changed jobs](../../src/premisewire/run_patch.py) | 23 | 9,870 | 11,852 | 21,722 | 6 | 8 | 3 | 0 |
| Latest status shortcut | 17 | 15,118 | 2,963 | 18,081 | 24 | 2 | 1 | 8 |

Including control messages, the three checked approaches used **73,122, 39,550 and 21,722 bytes** respectively. Changed jobs saved 45.1% against new captures and 70.3% against full histories. Each checked approach sent 16 live probes and closed all 11 old offers.

The latest status shortcut is a simulated negative control. A reader asks for just the revision and verdict. When the verdict changes or becomes unavailable, it pays for a full update at both desks. Otherwise it would reuse a cached copy without asking either desk. The eight stale results count **reliance on an expired authorization**, even though the historical value still matched. Two would also ignore revoked access. This is a policy simulation. No withdrawn report was actually reopened.

### Accounting rules

- The [harness](./__init__.py) counts compact UTF-8 JSON without a trailing newline. Each response to each desk counts separately. `requests` counts evidence requests answered, including the status lookup and any recovery transfer. The byte counts cover responses and the listed review messages. They exclude the request envelopes, previously acknowledged heads, independently delivered case and digest pins, initial setup, local files, authentication and transport framing.
- A full response contains every capture. A delta sends all captures since revision 2. A patch sends every intervening step, including outage markers, with the changed job observations. The measurements include 18 necessary present job rows across the two desks. Full and delta also use two explicit missing-job placeholders each, counted separately from repeated rows. Patches reset the job roster at a new attempt.
- One receiver's **cached file** disagrees at revision 1 while its database still holds the correct prefix. Both incremental approaches reject the mismatched file and leave the committed head intact. The collector sends an additional full history to that receiver only. That transfer accounts for all six repeated rows in the patch trials. A conflicting committed history cannot be overwritten with this fallback.
- Control bytes include withdrawal notices and replies, offers and arrival receipts, probes and confirmations. A lost withdrawal reply counts even though it never reached the sender. Reopening the sender and retrying added another 231 bytes. Evidence and control exclude all traffic before the update.
- As a compression baseline, compressing each evidence response independently with zlib 1.2.12 at level 6 used 18,068 bytes for full histories, 13,614 for new captures, 5,686 for changed jobs and 5,491 for the shortcut. Control messages were left untouched. Compression results can vary across environments.

These are synthetic schedules on local Python desks with trusted host routing. The test checks recovery and decisions under a chosen order. It cannot estimate customer savings, network latency, outage frequency or simultaneous changes on two machines. A fixed report on one machine may need no transfer.

## Reproduce

Run in the checkout on Python 3.11 through 3.14.

```sh
PYTHONPATH=src python3 -m experiments.renewals
PYTHONPATH=src python3 -m experiments.renewals --compressed
PYTHONPATH=src python3 -m experiments.renewals --details
```

All four Python versions emitted the same detailed JSON. The SHA-256 including the final LF was `94b2589500eb65226f0bf99fa4af7660e074c5c4c2c3b9e76d04eeac51f4aa6d`. The [tests](../../tests/test_renewal_study.py) also revoke permission between preparation and acceptance and remove the intermediate failure from a packet. Both checks prevent the attempted handoff.
