# When does checking a handoff earn its cost?

**Use a local lookup when one service owns current evidence.** A remote service can also answer a forwarded question from its own current jobs. Neither needs an earlier decision. When the recipient must check a previous decision, a conventional application and PremiseWire performed equally on these cases. The practical difference here was where the rule lived.

## What changed?

A release team originally required a new review on a failure anywhere after the opening pass. It then required one when the cited job evidence changed too. We used the same 72 synthetic test histories under [the old rule](../../examples/policies/v1.pw) and [the new rule](../../examples/policies/v2.pw).

| Review required | Yes | No | Unknown |
| --- | ---: | ---: | ---: |
| After a failure | 30 | 27 | 15 |
| After a failure or a changed citation | 63 | 3 | 6 |

The new condition affected 33 histories. It changed 24 negative and nine unknown answers to yes. This is the consequence of a policy choice, without a measurement of which reviews were useful. In the conventional comparator we encoded the decision separately in [Python](scenarios.py) and [Node.js](worker.mjs). In the shared implementation both readers used a single new file without changes to either interpreter. Both services must still install and approve the new version. A team with a shared configuration service can centralize its own rule too. We did not measure maintenance time.

## Can an old answer still be used?

Each direction included 186 handoffs. The Python process and a separate Node process each produced messages and checked the other process's bytes. The batch driver also compared their exact encodings. The direct application used authorized job rows, independently computed facts and a handwritten rule. The language readers verified feed history and policy bytes and evaluated the same question.

- 144 aligned deliveries were accepted. No matching answer was unnecessarily refused.
- 30 old deliveries were rejected by every checked method. Twelve arrived after reruns, twelve after policy changes and six after lost or restored contact. Fifteen still had the same answer. Rejection is correct for a snapshot-bound report, even if the conclusion is unchanged.
- Six senders lacked access. Six more messages reached a recipient whose permission had changed. No restricted decision was returned.
- Both current lookup controls answered 174 authorized questions, including the 30 changed cases. They had no prior answer to accept or reject.

## Costs for one direction

| Method | Sender decisions | Recipient decisions | Input bytes | Message bytes | Combined bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single owner | 0 | 174 | 712,764 | 0 | 712,764 |
| Forward question | 0 | 174 | 712,764 | 22,500 | 735,264 |
| Application JSON | 180 | 174 | 1,362,885 | 41,604 | 1,404,489 |
| Application digest | 180 | 174 | 1,362,885 | 5,760 | 1,368,645 |
| Policy JSON with facts and fired rules | 180 | 174 | 1,363,791 | 60,594 | 1,424,385 |
| Executable program | 180 | 174 | 1,363,791 | 132,393 | 1,496,184 |
| Policy stamp | 180 | 174 | 1,363,791 | 5,760 | 1,369,551 |

These are logical bytes for the synthetic schedule, including canonical JSON newlines and binary digests. We count a grant even for a denied desk. A forwarded or local request starts with the case, opening digest, goal and grant. Each deciding desk gets the complete feed, opening, case, target digest, grant, policy pin and goal. The application looks up the rule version locally. We charge each policy file once at each service, adding 906 bytes. We exclude installation of application code, batch framing, transport, authentication and retries. Inputs may already be local, so combined bytes are not network traffic.

Both 32-byte formats require the independent inputs. The application digest hashes the application's JSON answer with its case, offset, target, policy and goal. The stamp hashes a richer decision that includes all three facts and the list of fired rules. Use an executable program when another reader needs the actual observations and rules to query. For a fixed yes/no question, a simple application check remains attractive.

## Local processing time

| Method | Python sender µs | Node recipient µs | Node sender µs | Python recipient µs |
| --- | ---: | ---: | ---: | ---: |
| Forward question | 1.7 | 3.0 | 1.2 | 4.5 |
| Application JSON | 4.9 | 4.7 | 3.9 | 8.9 |
| Application digest | 7.3 | 5.8 | 5.4 | 10.4 |
| Policy JSON | 684.3 | 175.5 | 174.5 | 697.7 |
| Executable program | 714.4 | 170.7 | 169.9 | 730.5 |
| Policy stamp | 692.0 | 172.1 | 172.1 | 669.0 |

Medians from one local run on an Apple M5 with Python 3.12 and Node 26.5.0. One owner took 3.3 µs in Python. Each path had one warmup followed by the 144 aligned cases in rotating method order. Timings include the local operation and its message serialization or comparison. They exclude process startup, batch transport, loading trusted inputs and network latency. The application assumes trusted ordered rows. The language readers revalidate the complete feed and parse the policy each time. The gap includes that extra work. These measurements do not isolate interpreter speed. Shorter messages alone did little for total cost.

## Reproduce

Run from the checkout with Python 3.11–3.14 and Node.js 22 or 26. No account or network connection is needed.

```sh
export PYTHONPATH=src
python3 -m experiments.policy_exchange --details
python3 -m experiments.policy_exchange.cost
```

The first command produced SHA-256 `f28c337e01486dfc6f170d620af87b4d0fd5008b979ed8ad5923b729175fb90d` including the final newline. Timing output varies. [Open the replay and run the two services](../../docs/interval-policy.md). This comparison uses synthetic evidence and separate local processes. It measures neither customer demand nor behavior across a live distributed network.
