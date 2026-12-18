# What should a paused LangGraph review save?

A model drafts a release note. Someone reruns the job before a reviewer opens it. Which data should the workflow carry across that pause?

The [in-memory experiment](replay.py) uses LangGraph's [interrupt and resume](https://docs.langchain.com/oss/python/langgraph/interrupts) with an [in-memory checkpointer](https://docs.langchain.com/oss/python/langgraph/persistence). Each application stores only a draft in its graph state. All four pause before the same simulated event. The test recompiles each graph with its existing checkpointer and the current host, resumes with a Boolean and records the result outside the graph. The host independently chooses the recipient, note and field.

## What we observed in memory

LangGraph resumed all 76 workflows. We inspected 228 checkpoints including pending writes. Each policy below covers the same [19 cases](../../experiments/review_refs/RESULTS.md). All three checked paths use the same PremiseWire evidence checks. The unchecked path deliberately skips them. These are application policies running inside LangGraph. The results do not measure errors intrinsic to LangGraph.

| Application policy | Correct reports | Wrong reports | Withheld | Answer cells in paused drafts | Draft bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Forward copied answers | 6 | 13 | 0 | 34 | 2,911 |
| Compare copies to fresh values | 6 | 0 | 13 | 34 | 2,911 |
| Resolve the original references | 5 | 0 | 14 | 0 | 1,685 |
| Fill a fixed template on resume | 14 | 0 | 5 | 0 | 0 |

The two checks on drafts disagreed once. The same historical answers existed in a replacement queue. Fresh value comparison accepted the copied answers. References rejected the change in origin. Which behavior is desirable depends on whether the report must refer to that exact review. Teams can implement similar checks in their own application.

Use a fixed template if the host knows the layout. Use [references](../../docs/review-refs.md) when another worker must place fields and you want the checkpoint to omit their explicit values. Visible tokens still reveal repetition. The checkpoint needs access controls. The byte count covers only draft contents, excluding graph metadata, issuance and the final report. Recompilation here keeps the same process and memory. A production integration needs durable storage, independent authentication and idempotent delivery.

## What survived a process restart?

The [SQLite experiment](restart.py) repeats the four policies with LangGraph’s [SqliteSaver](https://reference.langchain.com/python/langgraph.checkpoint.sqlite/SqliteSaver). It keeps a separate database for each policy. A writer pauses all 76 workflows, closes the databases and exits. The coordinator checks the saved state, then applies the scripted changes. These include a permission withdrawal, a new build and a replacement desk with the same visible answers. A fresh receiver gets the trusted host configuration and requested fields through a pipe. Its only source of drafts is the saved graph. It resumes each thread with `Command(resume=True)`.

**Refusing delivery still leaves the earlier draft in storage.** All 76 outcomes matched the table above in each of three runs. The checked copy policy withheld all five unavailable reports, yet their nine original answer cells appeared 36 times in completed histories. The reference policy kept the explicit answers out of the graph. The direct template also did so and needed no draft.

| Policy | Answer cell occurrences at pause → completion | SQLite file size at pause → completion | Median resume invocation across runs |
| --- | ---: | ---: | ---: |
| Forward copies | 102 → 136 | 72 → 100 KiB | 3.051–3.155 ms |
| Check copies | 102 → 136 | 72 → 100 KiB | 3.393–3.527 ms |
| Resolve references | 0 → 0 | 64 → 96 KiB | 3.351–3.541 ms |
| Fill template | 0 → 0 | 60 → 88 KiB | 3.213–3.407 ms |

The writer saved each nonempty draft in two serialized checkpoints and one write. Completion added one checkpoint containing the draft. That accounts for three and four copies respectively of the 34 literal cells per copy policy. We measured exact occurrences in the stored values of live rows, separately from the size of the database files. File sizes include page overhead and any sidecars present after process exit. The harness reopens the files read-only to inspect state, channel values, pending writes and metadata. It also checks for literal ticket IDs, the publication digest and selected private host markers. This limited check cannot establish confidentiality. The synthetic reference drafts contain only token strings. **Never checkpoint raw model text on the assumption that resume validation will remove sensitive content.** Validate the input before it reaches the graph.

Each timing range spans three medians of 19 `invoke` calls, including the local delivery check. Case order rotates which policy runs first. Starting the new receiver, opening all four databases, preparing and resuming 76 graphs, collecting results and exiting took 0.996–1.005 seconds per batch. These local timings include no network round trips. The coordinator had already read the files, so filesystem caches may be warm. The experiment used Python 3.12.13, SQLite 3.53.4 and PremiseWire 0.38.0 on one Mac. It measures orderly process restarts. A crash during a delivery, retry handling and external side effects remain untested here.

## Reproduce

This optional test runs separately from the dependency-free wheel. From the project root use a dedicated Python 3.12 environment. Package installation needs access to a package index or a local cache. The replay uses no model or remote service.

```sh
d="$(mktemp -d)"
python3.12 -m venv "$d/env"
"$d/env/bin/python" -m pip install langgraph==1.3.4 langgraph-checkpoint==4.4.1
env -i PATH="$PATH" HOME="$d" TMPDIR="$d" "$d/env/bin/python" -BI integrations/langgraph/replay.py
```

For the restart test add the [SQLite backend](https://pypi.org/project/langgraph-checkpoint-sqlite/). Use the same environment and working directory.

```sh
"$d/env/bin/python" -m pip install langgraph==1.3.4 langgraph-checkpoint==4.4.1 langgraph-checkpoint-sqlite==3.2.0
env -i PATH="$PATH" HOME="$d" TMPDIR="$d" "$d/env/bin/python" -BI integrations/langgraph/restart.py
```

Both experiments check package versions, disable tracing and use disposable synthetic desks. The SQLite script enables strict MessagePack decoding. It emits a JSON report with counts, sizes and timing samples. Compare outcomes and draft counts across repetitions. Timing and serialization overhead vary. The in-memory report remains deterministic. With Python 3.12.13 and PremiseWire 0.38.0 its canonical output including LF had SHA-256 `05f0567ec67bae1d01042c091e704b22299b6dd54a3d5ba5de5932ae395bcf0b`.
