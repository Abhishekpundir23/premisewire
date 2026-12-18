# Asking about one pending review over MCP

A build failed, disappeared from the feed and eventually passed again. A reviewer asking about build status received the first failure at revision 3. A separate note tracking the same build’s receipt flagged revision 2 because rerunning passing jobs replaced the original receipt.

The [study](./__init__.py) asked about 12 notes individually in one local [MCP session](../../docs/mcp.md). Every reply agreed with the verified CLI queue and an independent calculation from job facts. Both the structured result and its text copy contained exactly the requested ID, attention and permitted cause. Nine reviews had new activity, two remained open and one was clear.

## Reproduce

Run from a checkout with Python 3.11 or later. The study creates an isolated temporary database and launches real CLI and stdio server processes. It uses synthetic observations and requires no network or model.

```sh
PYTHONPATH=src python3 -m experiments.review_tool --details > review-tool.json
```

The SHA-256 of the detailed output including the final LF is `4b428e2166667506a9d2f782b19dcc430c33132918cff3d3df57bf0e9421e238`. Omit `--details` for the totals alone. Private tickets and temporary paths stay out of the report.

## What crossed the process boundary

| Measurement | Bytes for 12 notes |
| --- | ---: |
| One `observer verify-causes` reply with the full queue | 2,239 |
| Projected results alone, one JSON object per note | 1,029 |
| Twelve MCP request lines | 1,363 |
| Twelve MCP response lines | 3,597 |
| MCP requests and replies together | 4,960 |

An individual reply cost 215 to 435 bytes. The 12 projections together were small, but MCP sent each twice, as structured content and as escaped text. The duplicate content and response framing added 2,568 bytes. Use the CLI for bulk verification inside a trusted host. Use the tool when a client needs one permitted answer. If the host already trusts the jobs and needs no incoming packet checked, it can compute the answer locally without exchanging messages.

Counts cover uncompressed UTF-8 after initialization using the adapter's `2025-11-25` protocol and integer request IDs 1 through 12. The CLI array and each JSON-RPC line include the trailing LF. In the detailed rows, `packet` and `payload` count canonical JSON objects alone, while `request` and `response` count the actual lines. The comparison excludes process startup, command arguments, the 6,473-byte local feed, private files, control calls and retries. Other protocol versions, ID lengths and client encodings can change these sizes. The measurement says nothing about model tokens or time saved.

## How the study checked each answer

The eight observations were pass, pass, fail, missing, pass, fail, fail and pass. The host confirmed different subsets of notes at revisions 3, 4 and 6. The [job reference](../review_cause/__init__.py) received attempt numbers, required job IDs, states and conclusions, plus fingerprints to locate original baselines. It derived display checkpoints from the schedule and received no precomputed build verdicts, receipts or desk decisions. The study compared every complete sender packet to that reference, checked the CLI's exact output bytes, then derived each permitted tool result from the verified queue. The CLI and MCP share verification code.

Five first events changed selected fields. One marked evidence lost and one marked it restored. One noted withdrawn access and another reported an initially withheld comparison. The remaining three replies had no cause. An unchanged stale receipt in the clear case illustrates why a clear review cannot establish that a receipt is current.

Seven control requests returned the same generic error text without a structured result. In a running session the study requested an unknown ID, substituted a different reviewer's packet with the same public ID and visible event, removed a neighboring cause, removed the feed, then withdrew another note's grant. Each reversible failure was followed by a successful read using intact inputs. In two fresh sessions the host waited for a successful read, then confirmed a different note in one session and advanced the publication in the other. Each change invalidated a subsequent read of the first note. These controls show behavior under the tested host changes. They do not measure client authentication, timing leakage, model reliability or customer demand.
