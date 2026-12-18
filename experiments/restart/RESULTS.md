# What survives a restart?

**The versioned lookup and saved references agreed on all 19 reports.** A fixed host template was simpler when no draft was needed. References avoided a shared table of handles. Both draft methods depend on the same live PremiseWire evidence checks. A separate [LangGraph SQLite replay](../../integrations/langgraph/README.md) shows why the contents of a paused workflow matter even when its eventual delivery is correct.

## Reproduction

Use a local POSIX filesystem and Python 3.11 or newer. The [checkpoint guide](../../docs/review-checkpoint.md) walks through a real command-line handoff and an invalidation.

```sh
PYTHONPATH=src python3 -m experiments.restart --details > restart.json
PYTHONPATH=src python3 -m experiments.restart --repeats 15
```

The first command's canonical output including LF has SHA-256 `e968d1d6710dae53a5879893a4409459b4ecd7ccfe5739732101a745faac4f8a`. Raw tickets, random handles, host paths and timings are absent. The second command adds machine-dependent measurements.

## What crosses the pause

A coordinator prepares the [same 19 cases](../review_refs/RESULTS.md) using separate synthetic review desks. It computes the expected historical fields directly from captured jobs and known display positions. One fresh Python process receives only the offered tokens, selections and destination folders. The coordinator waits for it to exit, checks the exact bytes of every saved file and keeps digests outside the draft folder. It then applies the scripted changes. A different interpreter receives trusted host inputs, the intended field order, the checkpoint paths and saved digests. It opens files anew. No draft selects a field for delivery.

| Application | Correct | Wrong | Rejected at save | Withheld on resume | Valid withheld | Draft files | Draft bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fill a fixed template from current evidence | 14 | 0 | 0 | 5 | 0 | 0 | 0 |
| Resolve short [SQLite handles](lookup.md) | 5 | 0 | 2 | 12 | 0 | 17 | 767 |
| Resume saved references | 5 | 0 | 2 | 12 | 0 | 17 | 1,487 |

- Two drafts fail before saving. One repeats a token and one contains a character that puts a token outside the menu. This is why the byte totals differ from workflows that save all 19 drafts.
- Five intact drafts match the receiving review. Of the remaining 12, five misuse genuine choices, one comes from another reviewer and one comes from a replaced desk with identical answers. The last five lose access, a pending ticket, the current publication, a packet or the feed during the pause.
- A fixed template ignores the draft and rechecks the source jobs through `review_values`. It answers whenever the requested evidence is accessible, including when the unused proposal would have failed. All three paths withhold the five unavailable reports.
- The output counts canonical draft bytes only. Each saved file also needs an independently kept digest. The host retains its evidence, configuration and review data. The lookup additionally retains a private registry with note IDs and field names. Shorter lookup handles explain its smaller drafts. Both formats omit explicit answers and expose repeated selections.
- After the ordinary run the coordinator removes only its disposable registry. A third fresh reader tries the five intact drafts. The template and references still return five reports each. The lookup returns none. This tests a dependency, without estimating how often an application would lose its table.

## Recovery time

The timed run launches 15 fresh receivers per interpreter. Each handles all 19 cases in one process. Method order rotates by case and repetition. Per-method medians cover the five mutually eligible reports per repetition, 75 reads per column. Whole-batch medians include interpreter launch, imports, IPC, all three methods and process exit. Issuance, saving and host changes are separate. Filesystem caches may be warm.

| Local Python | Direct median | Lookup median | Reference median | Batch median |
| --- | ---: | ---: | ---: | ---: |
| 3.11 | 0.953 ms | 1.099 ms | 0.997 ms | 79.737 ms |
| 3.12 | 0.985 ms | 1.137 ms | 1.036 ms | 97.977 ms |
| 3.13 | 0.931 ms | 1.081 ms | 0.976 ms | 83.796 ms |
| 3.14 | 0.959 ms | 1.107 ms | 1.007 ms | 92.254 ms |

These measurements come from one Mac with local storage. No model, network, external delivery or private customer traffic was involved. Both hosts share the same administrative boundary. The coordinator survives. Losing its trusted pins, restoring independent services and acknowledging a delivery after a crash remain separate problems.

## Model replay

An additional private replay used 112 archived full-reference replies from the [original study](../ref_copy/RESULTS.md) and a subsequent synthetic follow-up with different identifiers, lengths and references. Each reply went through strict and spacing-tolerant parsing. All 224 delivery decisions matched the corresponding direct verifier. Of these trials, 23 strict and 79 spacing-tolerant drafts reached disk. Every saved draft resumed correctly and all 102 were withheld after ticket confirmation. The 79 accepted model calls include 23 accepted under both policies. Different calls can produce identical text.

On the 24 follow-up questions per model, Qwen3 1.7B delivered 0 under strict formatting and 24 with JSON spacing allowed. Qwen3 0.6B delivered 8 with either reader and never got the same request right in both menu orders. Fifteen of its follow-up replies hit the output limit. The trial reused archived output. The commands above run the process study only. The captures and model weights remain private.
