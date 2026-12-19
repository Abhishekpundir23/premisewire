# Can a second agent verify a LangGraph decision history?

A LangGraph application and PremiseWire agreed on **3,377 published verdicts across 1,222 histories**. A team that trusts its own workflow can answer these questions directly from the checkpoints. The reason to use PremiseWire here is to let a second service check a report against independently trusted records.

## What ran

We used the [paired delivery study](../../experiments/visibility/RESULTS.md) with 60 synthetic cases. Each history opens with a saved set of messages and applies the remaining messages in pairs, publishing an odd last message on its own. The [application](visibility.py) uses a single graph node to evaluate each update with a [separate dictionary interpreter](../../experiments/transfer/checkers.py). Each graph thread receives a case ID and a list of arriving report IDs. The node accumulates those IDs and stores the verdict and active facts. It looks up the original reports in the trusted fixtures.

The application publishes at the end of a completed invocation. We used synchronous durability, closed the SQLite database, reopened it, compiled the graph again and read the history. Of 10,131 checkpoints, 3,377 were finished invocations. These include 1,222 openings and 2,155 later commits. The application recovered all the expected groups. Its verdicts and all 4,888 findings matched the visibility query. The application chooses when to publish. Other workflows can use a different rule.

We then gave the Python and Node.js readers the original fixture schedule as an independent record. Both verified every report reconstructed from the graph. For 1,074 histories we could split a pair into separate saves while keeping exactly the same events and final snapshot. Both readers rejected all 1,074 reports made with that alternate schedule. **573 of those reports had the same answers to all four summary questions.** The other 501 are the differences in the paired study. Rejecting a report from a different history requires a trusted record of grouping outside the report.

## What it costs

Across all histories, canonical application logs containing verdicts and active IDs used 220,269 bytes. Visibility reports used 911,450 bytes, including snapshot digests, grouped IDs, changes and hypothetical interior answers. These counts exclude the final newline, the underlying events, trusted inputs, workflow metadata, database files and network overhead. They compare two representations of results. They say nothing about the relative size of the two databases.

This experiment exercises [LangGraph checkpoints](https://docs.langchain.com/oss/python/langgraph/checkpointers) and a separate verifier on one machine. It establishes no difference in production reliability or speed. The [restart and delivery tests](README.md) cover other failure modes.

## Reproduce

Use Python 3.12 and Node.js 22+ in a checkout. Install the optional workflow dependencies in their own environment. The run uses only synthetic fixtures. No model or service is required.

```sh
d="$(mktemp -d)"
python3.12 -m venv "$d/env"
"$d/env/bin/python" -m pip install langgraph==1.3.4 langgraph-checkpoint==4.4.1 langgraph-checkpoint-sqlite==3.2.0
env -i PATH="$PATH" HOME="$d" TMPDIR="$d" "$d/env/bin/python" -BI integrations/langgraph/visibility.py
```

With PremiseWire 0.53.0 the JSON output including its final newline had SHA-256 `f940032f840b610b37dc49ff4d04c789f23f05987608279483fd8b3468e0265b`. The output includes the package version.
