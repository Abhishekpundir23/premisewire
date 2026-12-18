# What should a paused LangGraph review save?

A model drafts a release note. Someone reruns the job before a reviewer opens it. Which data should the workflow carry across that pause?

The [local experiment](replay.py) uses LangGraph's [interrupt and resume](https://docs.langchain.com/oss/python/langgraph/interrupts) with an [in-memory checkpointer](https://docs.langchain.com/oss/python/langgraph/persistence). Each application stores only a draft in its graph state. All four pause before the same simulated event. The test recompiles each graph with its existing checkpointer and the current host, resumes with a Boolean and records the result outside the graph. The host independently chooses the recipient, note and field.

## What we observed

LangGraph resumed all 76 workflows. We inspected 228 checkpoints including pending writes. Each policy below covers the same [19 cases](../../experiments/review_refs/RESULTS.md). All three checked paths use the same PremiseWire evidence checks. The unchecked path deliberately skips them. These are application policies running inside LangGraph. The results do not measure errors intrinsic to LangGraph.

| Application policy | Correct reports | Wrong reports | Withheld | Answer cells in paused drafts | Draft bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Forward copied answers | 6 | 13 | 0 | 34 | 2,911 |
| Compare copies to fresh values | 6 | 0 | 13 | 34 | 2,911 |
| Resolve the original references | 5 | 0 | 14 | 0 | 1,685 |
| Fill a fixed template on resume | 14 | 0 | 5 | 0 | 0 |

The two checks on drafts disagreed once. The same historical answers existed in a replacement queue. Fresh value comparison accepted the copied answers. References rejected the change in origin. Which behavior is desirable depends on whether the report must refer to that exact review. Teams can implement similar checks in their own application.

Use a fixed template if the host knows the layout. Use [references](../../docs/review-refs.md) when another worker must place fields and you want the checkpoint to omit their explicit values. Visible tokens still reveal repetition. The checkpoint needs access controls. The byte count covers only draft contents, excluding graph metadata, issuance and the final report. Recompilation here keeps the same process and memory. A production integration needs durable storage, independent authentication and idempotent delivery.

## Reproduce

This optional test runs separately from the dependency-free wheel. From the project root use a dedicated Python 3.12 environment. Package installation needs access to a package index or a local cache. The replay uses no model or remote service.

```sh
d="$(mktemp -d)"
python3.12 -m venv "$d/env"
"$d/env/bin/python" -m pip install langgraph==1.3.4 langgraph-checkpoint==4.4.1
env -i PATH="$PATH" HOME="$d" TMPDIR="$d" "$d/env/bin/python" -BI integrations/langgraph/replay.py
```

The script checks the versions and disables tracing. It uses only synthetic temporary desks. With Python 3.12.13 and PremiseWire 0.37.0, the canonical output including LF had SHA-256 `c57419cba1787eb18bf66912ccbe69c85a6f902fe0aafe8718503f2de744b344`. The output records interpreter and package versions.
