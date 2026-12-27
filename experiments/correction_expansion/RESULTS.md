# Show all kept the original rows in place

The writer asks to see every active claim. Should we replace the first two rows with a chronological list, or keep them and append the rest? In **32 synthetic conversations**, replacement moved **23 of 24** existing rows across 12 expansions. Appending moved **none**. Both approaches offered exactly the same IDs and kept **None of these** available.

The [planned comparison](PLAN.md) passed its engineering criteria. Append used **18.1% fewer protocol bytes** than sending a second menu. Rebuilding the chronological menu locally was slightly cheaper still. The main reason to use append is stable ordering and a final reply tied to the exact opening. When minimizing questions matters most, show the full list first.

## What the writer sees

The two initial suggestions included 20 of 24 intended claims. The simulation expanded for the other four and all eight ambiguous requests. It assumes perfect recognition of the intended claim and uses None for ambiguity. All short paths therefore asked 44 questions against 32 for full first.

| Path | Questions | Reinserted claims | Original rows moved | Words counted | Protocol bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full first | 32 | 0 | 0 | 2,208 | 11,730 |
| Replace by sending the list | 44 | 24 | 23 | 1,571 | 14,478 |
| Replace by rebuilding locally | 44 | 24 | 23 | 1,571 | 11,839 |
| Append locally | 44 | 0 | 0 | 1,345 | 11,851 |

Replacement moved the two original IDs a combined 91 row positions. Append avoided reinserting 226 words of claim labels. If the writer reads the first two labels again after expansion, count **1,571** words for append too. This simulation measures neither reading time nor errors by people. It tracks positions in the list, without observing pixel locations, focus or scrolling.

## Where the bytes went

Both hosts already had the journal, the exact request, and a trusted way to receive authenticated selections. We counted canonical menu and reply bytes only. Rebuilding locally eliminated 2,639 bytes of second menus. The new final reply costs one extra byte per expansion over the old full-view reply. It binds the ordered display through the original Show all action. The 12 local displays totaled 2,339 bytes at each host. That excludes other state, grant lookups, journal synchronization and the independent action channel.

| Active claims | Expansions in 8 cases | Repeated words | Rows moved by replacement | Distance | Full first bytes | Replace bytes | Local replace bytes | Append bytes | Local display bytes |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 3 | 64 | 5 | 7 | 2,615 | 3,513 | 2,955 | 2,958 | 483 |
| 5 | 4 | 73 | 8 | 20 | 2,767 | 3,921 | 3,091 | 3,095 | 730 |
| 8 | 3 | 53 | 6 | 36 | 3,006 | 3,654 | 2,961 | 2,964 | 618 |
| 12 | 2 | 36 | 4 | 28 | 3,342 | 3,390 | 2,832 | 2,834 | 508 |

The larger lists here expanded less often. Eight cases per size cannot establish a general cutoff. In the separate stress test where **all 32** expanded, replacing the list moved 57 of 64 rows a total of 219 positions. Append still moved zero. Counting the 647 repeated words once gave 2,368 words against 3,015 on replacement. Both short paths asked 64 questions. Sending the replacement took 21,857 bytes, rebuilding it took 14,559 and appending took 14,591. The 32 local displays totaled 6,498 bytes per host. Full first remained at 11,730 bytes and 2,208 words.

## Can the other reader verify an answer?

Python and Node.js independently reconstructed identical displays for all 32 histories. Each reader produced and verified the same 224 ID replies and 32 explicit None replies. The test harness compared local displays as a check. The [working example](../../docs/correction-expansion.md) sends no display packet.

Each reader rejected all 128 invalid choices, 32 reordered displays, 256 substitutions of a trusted choice and 512 uses of a reply at the wrong stage. After revocation, renewal or a journal correction, each rejected 96 attempts to expand, 768 to answer and 768 to verify. In the correction tests, 192 of the old ID replies still named active claims. They too required a fresh question.

A valid reply can still name the wrong eligible claim. A second copy of the same current exchange can also pass. Each host must authenticate actions, retain the active stage and retire it after use. No path changes a record.

## Reproduce locally

Run in the checkout with Python 3.11+ and Node.js 22+.

```sh
PYTHONPATH=src python3 -m experiments.correction_expansion
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_correction_expansion*.py'
```

The [32 histories](cases.json) are original English examples. A separate review of shuffled requests and active assertions reproduced all 32 author labels without access to those labels. An independent calculation from the histories agreed on word counts, movement and bytes. Both are internal checks. No model comparison or human trial was conducted.

The [ranking rule](../../docs/correction-choices.md#ranking-and-private-packets) uses the number of eligible claims plus one minus the number sharing each matched term. The earlier study always had six eligible claims. Here the number varies. The [scorer](study.py) freezes the plan, cases, evaluation code and relevant Python and Node.js modules with the local fingerprint `8192efabb20b213f5adf2260c8c80d98ab423b7525db4d0e99625a59e05dfe6d`, recorded before the first replay on 27 December 2026. Materials are published together.
