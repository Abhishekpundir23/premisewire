# Query a snapshot from an AI client

The local Model Context Protocol (MCP) adapter loads one PremiseWire document at startup. An agent can inspect a conclusion, test a hypothetical assertion and identify which unresolved input to investigate next. No call can modify the document, read another file or initiate an external action.

For an archived recommendation, the separate [archive server](brief.md#serve-one-fixed-check-over-mcp) exposes a single `get_brief` tool. Its checked claim, explanation and optional comparison use a host-selected publication fixed at startup.

For a pending review, the [review server](review-tool.md) offers `get_review_cause`. It rechecks the publication, evidence and current tickets for one reviewer on each call.

## Connect

Use Python 3.11 or later. From the repository root, create an environment and install the local package if you have not already done so.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/python -m premisewire.mcp src/premisewire/samples/release.pw
```

The last command waits for newline-delimited JSON-RPC on stdin. Close stdin to exit. Normally the client launches this process. In a client that accepts an `mcpServers` configuration, replace both absolute paths with paths on your machine.

```json
{
  "mcpServers": {
    "premisewire": {
      "command": "/absolute/path/to/premisewire/.venv/bin/python",
      "args": [
        "-m",
        "premisewire.mcp",
        "/absolute/path/to/premisewire/src/premisewire/samples/release.pw"
      ]
    }
  }
}
```

Restart the process to load a revised document. A running process continues to serve the exact snapshot it opened, even if another application changes the file.

## Try a release review

Ask your client to make these three calls in order. The bundled sample ends with a reviewer explicitly disputing approval.

| Tool | Arguments | Expected outcome |
| --- | --- | --- |
| `inspect_state` | `{"goal":"release.ready"}` | `refuted` by the `blocked` rule |
| `simulate_claim` | `{"goal":"release.ready","agent":"reviewer","literal":"review.clear"}` | `unknown` because the two active claims put `review.clear` in conflict |
| `inspect_state` | `{"goal":"release.ready"}` | Still `refuted` with the original snapshot digest |

A hypothetical assertion leaves earlier assertions active. To resolve this particular conflict in the real history, the reviewer would need to withdraw the disputed assertion and supply the corrected observation through the normal write path. The MCP tools cannot do that.

## Find the next question

Consider an earlier point in the release sample, when CI reported a pass and QA reported a failure. To reproduce that snapshot in the CLI, run these commands from the repository root.

```sh
premisewire investigate src/premisewire/samples/release.pw release.ready --step 4
premisewire investigate src/premisewire/samples/release.pw release.ready --step 4 --unavailable tests.pass
```

For the same inquiry over MCP, start the server with a copy of the sample ending at event `qa:1`. Call `next_question` with `{"goal":"release.ready"}`. The tool suggests investigating `tests.pass`. The current release status is `unknown`. The `question.outcomes` object compares hypothetical resolutions.

| Resolution of the test dispute | Resulting release status |
| --- | --- |
| `supported` | `supported` |
| `refuted` | `refuted` |
| `unchanged` | `unknown` |

The question identifies authorized sources, active support IDs on both sides and individual withdrawals that would change the goal. A resolution assumes all contrary support has been removed. Adding another passing assertion alone would leave the disagreement intact. When several facts need to change together, a `witness` can show the other input resolutions under which the question matters.

If the inquiry is inconclusive, call `next_question` with `{"goal":"release.ready","unavailable":["tests.pass"]}`. The result has `question: null` and `stable: true`. Here the only remaining question has been set aside, so the status stays `unknown`. Stability is conditional on holding settled and unavailable inputs fixed. It gives no assurance about future corrections. A null `stable` means the planner could not establish stability either way.

Pass all unavailable inputs on each call as a list of distinct unsigned input names. In the CLI repeat `--unavailable` once per input. When new evidence arrives, reload the revised document and reassess which inputs are still unavailable. The server never records a hypothetical answer.

The MCP result shows up to eight support IDs per sign. `positive_count` and `negative_count` give the totals. The tool omits a witness as a whole if needed to fit the 8 KiB summary. Check `truncated` for omitted details and `mode` for exact or bounded planning. The CLI returns the full planner output.

In exact mode, divide `cost.questions` by `cost.worlds` to get the average number of questions under the planner’s equal weighting of all three answers. For this dispute, three questions across three possible answers means one question on average. The result describes a model of the inquiry. Actual people may find some questions harder to answer than others.

## Inspect a proposed review

The server advertises three tools by default. To let a client compare a draft against the committed record, supply a proposal when starting the process.

```sh
premisewire example visit > visit.pw
premisewire example visit --proposal > visit.json
premisewire mcp visit.pw --proposal visit.json
```

Call `inspect_review` with `{}`. In this sample, committed `status` is `unknown`, while `proposed` and `preview` are both `supported`. All four reports remain unchecked. The suggested `next` report is `scheduler:3`. A separate `inspect_state` call for `visit.ready` still returns `unknown`.

To inspect existing reviewer choices, restart with `premisewire mcp visit.pw --proposal visit.json --decisions choices.json`. The module entry point accepts the same flags. Both require local files, as stdin carries protocol traffic. Startup checks the proposal against the snapshot and the choices against the proposal’s `review_id`. A client cannot change the goal, submit choices or supply a file path through this tool.

- `status` is committed. `proposed` uses the original draft. `preview` applies the reviewer’s choices together and keeps all other guesses. A null result means a reading is unresolved or a withdrawal is inconsistent. Check `proposed_issue_count` and `issue_count` for withdrawal problems in the respective versions.
- `report_count` counts all reports. `pending_count` counts those without a reviewer choice. `unresolved_count` counts those explicitly deferred by the reviewer.
- `possible` covers all valid ways to resolve pending and deferred readings. In `bounded` mode the range can include extra outcomes. An empty range signals inconsistent choices. A null `next` means no further report is suggested.
- `settled` means all valid completions agree. Check `requires_assertion` even when settled. Each listed report must actually make a yes or no claim for a selected withdrawal to be valid.
- `change.reports` lists edits that reproduce a changed draft verdict. `minimum` says whether the search proved the set smallest. A null `change` means no difference between two valid verdicts was established.

For example, marking `scheduler:1` unclear and having `scheduler:3` withdraw `report:scheduler:2` changes the preview to `unknown`. Both edits are needed. That conclusion relies on `scheduler:2` making a claim. Confirm the original text locally before relying on the withdrawal.

The summary includes the snapshot digest, proposal identifier and relevant report IDs. It omits source text, target maps and detailed issue messages. The 8 KiB budget preserves the entire set of required assertions and joint edits. Use [Studio or the original proposal](review.md) to read the reports locally.

## Trace a correction across agents

Launch a separate, read-only server with the two [network versions](network.md) chosen by the host.

```sh
premisewire mcp-trace examples/network/before.pwn examples/network/after.pwn
```

By default this mode exposes three read-only tools. All report the same earlier and later network fingerprints. Requests cannot choose files, add observations or change availability. The examples below are tool arguments.

| Tool | Arguments | Result in the example |
| --- | --- | --- |
| `list_decisions` | `{}` | Lists four decisions to review. Build, packaging and the coordinator changed verdicts. QA needs to renew its receipt. Docs and support remain current. |
| `inspect_decision` | `{"node":"coordinator"}` | Returns the earlier and later verdicts, the two affected direct readers, one underlying origin and the smallest example `["build:checks.pass"]`. |
| `check_followup` | `{"node":"qa","proposed":"keep"}` | Recommends `refresh` with `matches=false`. QA has support from another source and must update its citation. |

Use [the follow-up policy](followup.md) for previously supported recommendations. The server derives the step from the trace it built from the host's histories. Omit `proposed` to request guidance only. A mismatch is a valid response with `isError=false`. An invalid proposal or a baseline without support returns a tool error. Check `isError` before interpreting `matches`. The server cannot perform the step.

For changed verdicts, `inspect_decision` returns an `example` showing one complete group of original input changes. `total` counts all tied minimum groups. Beyond 16 relevant input changes the summary returns `minimum=false` with null `example` and `total`. For unchanged or blocked decisions all three fields are absent. A receipt renewal can therefore have nonempty `origins` with no example.

Restart with `--unavailable qa` to mark QA unreachable. Both QA and the coordinator have `state="blocked"`, `after=null` and `missing=["qa"]`. The old answer still appears under `before`. Clients must check the state before using a verdict. Restart with fresh local histories to see new evidence.

Summaries omit observation text and stay within 8 KiB. Node names, goal names, input labels, dependency relationships and verdicts can still be sensitive. Share only with an authorized client. A verified local comparison describes a record and carries no release permission.

### Return a reply for later delivery

The host can bind one target and one request ID at startup. Here, the second file is the evidence available at review time.

```sh
premisewire mcp-trace examples/network/before.pwn examples/network/after.pwn \
  --reply-for qa --request qa-29
```

This enables a fourth read-only tool, `get_reply`. Call it with `{}`. The response contains a checked `premisewire/reply/1` object and its canonical text. Forward the text block unchanged to the receiving application. The tool takes no paths, proposed actions, targets or request IDs from the model. Repeated calls yield the same record. A missing dependency of QA or a baseline without support prevents startup in this mode.

The reply describes only the two snapshots selected by the host. [Check it again at delivery](reply.md) with the original request context and a fresh third snapshot. Have application code read `current` before presenting an earlier step as current.

## Interpret the result

- The client receives `structuredContent` plus an equivalent serialized JSON text block for compatibility. Check `isError` first.
- `snapshot` identifies the loaded policy and complete event history. It always refers to the baseline, including in simulations. A simulation also returns `hypothetical: true`, the temporary claim ID, and the previous status in `before`. Two trials can reuse an ID because neither is committed.
- `positive` and `negative` contain direct rule or event IDs supporting each sign. `premises` shows the states of direct rule inputs. Call `inspect_state` on an input to trace the next layer.
- `frontier` describes ways to resolve unsettled inputs. Each inner list is one complete set of conditions. A resolution can require withdrawing contradictory evidence. See [evaluation semantics](semantics.md).
- For `inspect_state`, `withdrawal_count` is the number of active assertions whose individual withdrawal would change the goal. `withdrawals` lists up to eight of those event IDs with the hypothetical resulting status. The top-level status still describes the loaded snapshot. To see every effect, use `premisewire impact FILE GOAL`.
- `inspect_state` and `simulate_claim` include up to eight direct support IDs per sign, six direct rules and three resolution sets per sign. To reserve room for metadata within an 8 KiB summary, when the core fields exceed 7,680 compact JSON bytes, they omit rules, premise states and resolution sets together. `truncated: true` signals omitted detail or a bounded search. Inspect the original document for a complete history.

## Scope and trust

Use a trusted local file and a client allowed to see its contents. Tool discovery enumerates goal, agent and literal names. Replies expose rule structure, event IDs, a digest and derived states. The adapter omits free-form evidence from tool results. The client can still share its context with a model provider. Keep sensitive identifiers out of the source when that is inappropriate.

The source policy limits which input each agent can assert in a simulation. An agent name is a model parameter and carries no proof of identity. Neither a simulation nor a supported conclusion grants permission to take an action.

The adapter implements a narrow [stdio](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio) [tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) interface. It accepts [per-request metadata](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning) for revision `2026-07-28`, plus the [initialization handshake](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle) for `2025-11-25` and `2025-06-18`. It processes requests sequentially, caps each input line at 64 KiB including the newline, and does not interrupt a calculation already underway. HTTP transport, subscriptions, background tasks and tool writes are outside this adapter.

## Reproduce the checks

Run the protocol tests without any MCP packages.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test*mcp.py' -v
```

The following optional client smoke test uses the Python MCP SDK in a separate environment and the bundled sample. From the repository root, run it with [uv](https://docs.astral.sh/uv/) installed. It exercises client discovery and the three default tools without a model account.

```sh
uv run --no-project --with mcp==2.3.0 python - <<'PY'
import asyncio
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters


async def check():
    src = Path("src").resolve()
    sample = src / "premisewire" / "samples" / "release.pw"
    launch = StdioServerParameters(
        command=sys.executable,
        args=["-m", "premisewire.mcp", str(sample)],
        env={"PYTHONPATH": str(src)},
    )
    async with Client(launch) as client:
        tools = await client.list_tools()
        assert {t.name for t in tools.tools} == {"inspect_state", "simulate_claim", "next_question"}
        query = {"goal": "release.ready"}
        trial = dict(query, agent="reviewer", literal="review.clear")
        before = await client.call_tool("inspect_state", query)
        simulated = await client.call_tool("simulate_claim", trial)
        plan = await client.call_tool("next_question", query)
        after = await client.call_tool("inspect_state", query)
        assert before.structured_content == after.structured_content
        assert before.structured_content["status"] == "refuted"
        assert simulated.structured_content["status"] == "unknown"
        assert plan.structured_content["question"] is None
        assert plan.structured_content["stable"]
        print(client.protocol_version, "inspection, simulation and planning passed")


asyncio.run(check())
PY
```
