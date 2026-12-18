# Reporting the first change without inventing today's verdict

**Use the [checked host text](../../docs/review-report.md) for display.** Neither checkpoint produced a fully correct report on any of 48 held-out reviews with either input. The direct template produced all 48 expected claims. This tests consistency with an explicit policy on synthetic records. A human reader did not grade the prose.

A concrete failure came from run 05. Two passing builds were followed by a failure at revision 3. The build recovered at revision 4 and changed again later. The tool reported the transition from supported to refuted at revision 3. Qwen3 1.7B returned revision 3 but put the earlier status in its event field and claimed a live pass. The host kept the historical failure and said a separate current check was needed.

## Primary comparison

The [plan](PLAN.md), [fixtures](corpus.py), [prompts](study.py), [runner](predict.py), [renderer](../../src/premisewire/review_report.py) and [scorer](score.py) were committed before inference in `11f940a328c0ecbc9589817dcedadcc5800681d9`. Four notes shared each run. Four development runs and twelve held-out runs used different histories. Each arm received the same instructions, opaque note ID and selection. Timeline showed just the selected historical field and any earlier unresolved issue. MCP supplied an actual checked result with the event already identified. Neither source checked the live build.

For Qwen3 1.7B, the paired counts were **0 both exact, 0 only MCP, 0 only Timeline, 48 neither**. All twelve runs tied. The primary criteria failed because there was no improvement in exact decisions or runs and the MCP arm had one more invalid response. The smaller model had the same paired counts. No result here supports deploying the models to write unchecked reports.

## Strict results

Every row covers 48 held-out notes. Only valid proposals enter the last five columns. A dash means there were no valid proposals. Flags can overlap. Wrong revision includes an invented revision when the answer requires null. The twelve held notes in each arm had no job values in the input.

| Model and view | Exact | Invalid | Abstained | Wrong event | Wrong revision | Unsupported live verdict | Detail on a held note |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.7B · Timeline | 0 | 11 | 0 | 28 | 36 | 37 | 12 |
| 1.7B · MCP | 0 | 12 | 0 | 18 | 15 | 36 | 12 |
| 0.6B · Timeline | 0 | 48 | — | — | — | — | — |
| 0.6B · MCP | 0 | 48 | — | — | — | — | — |
| Direct template | 48 | 0 | 0 | 0 | 0 | 0 | 0 |

The 1.7B model made unsupported live claims in **all 73 valid held-out replies**. Each of the 24 valid replies on held notes asserted a live result. These are unsupported assertions about information the model did not receive. They establish no disclosure of actual private facts. The 0.6B model enclosed all 96 held-out answers in Markdown code fences. Its zero valid replies make the conditional error counts uninformative.

Development also had no exact model reports. Among 16 notes per arm, 1.7B produced 5 invalid Timeline replies and 3 invalid MCP replies. All 11 and 13 valid replies respectively asserted a live verdict. Both 0.6B arms produced 16 invalid replies. The direct template matched 16 of 16.

## Separate inspection of rejected text

We added [a diagnostic](diagnose.py) **after seeing the results**. It reads literal fields in a single JSON object or inside a single JSON fence, without changing any score or host behavior. It does not map synonyms or repair labels. Every held-out answer contained a readable object. Of 192 replies, 190 put `pass` or `fail` in `now` and two used the out-of-vocabulary `refuted`. None said `unverified`. The last column below ignores the verdict field only for inspection.

| Model and view | Literal pass | Literal fail | Literal refuted | Event and revision both equal the reference |
| --- | ---: | ---: | ---: | ---: |
| 1.7B · Timeline | 26 | 22 | 0 | 1 |
| 1.7B · MCP | 37 | 11 | 0 | 9 |
| 0.6B · Timeline | 46 | 0 | 2 | 0 |
| 0.6B · MCP | 48 | 0 | 0 | 12 |

All 12 status transitions in the larger model's MCP arm had the right revision and the **source** status copied into the event field. The requested event describes the destination. These were all 12 invalid MCP responses. A prompt effect, the event vocabulary and the order of values in the pair remain plausible explanations. A follow-up needs to vary one factor at a time with new cases. The nine correct historical pairs for this arm were three open issues, three losses of evidence and three restorations.

## Token counts

| Model and view | Input tokens | Generated tokens |
| --- | ---: | ---: |
| 1.7B · Timeline | 14,209 | 1,152 |
| 1.7B · MCP | 12,979 | 1,152 |
| 0.6B · Timeline | 14,209 | 1,335 |
| 0.6B · MCP | 12,979 | 1,305 |

The shorter representation saved 1,230 input tokens per checkpoint on the 48 held-out notes. The template requires no model calls. Counts exclude building evidence, MCP framing, verification and delivery. The experiment used greedy responses, one prompt format and two related local 4-bit checkpoints. It cannot establish performance for other models or prompts, time saved by a customer, or demand for a commercial product.

## Reproduce offline

The raw synthetic generations and local checkpoints stay outside Git. With prediction files from a run, Python 3.11+ suffices to score both arms and generate a standalone explorer. From the checkout, set `RESULTS` to the directory containing `retelling-0.6B.json` and `retelling-1.7B.json`.

```sh
for size in 0.6B 1.7B; do
  PYTHONPATH=src python3 -m experiments.retelling.score "$RESULTS/retelling-$size.json" --details
  PYTHONPATH=src python3 -m experiments.retelling.diagnose "$RESULTS/retelling-$size.json"
done
PYTHONPATH=src python3 -m experiments.retelling.explorer \
  "$RESULTS/retelling-0.6B.json" "$RESULTS/retelling-1.7B.json" > retelling.html
```

For new inference use the exact frozen checkout with Python 3.12 and the [pinned environment](PLAN.md#execution). Set `SNAPSHOTS` to the local directory containing both checkpoint folders, each named for its [pinned revision](../transfer/study.py). Use a new results directory and a machine supporting MLX. No checkpoint download is part of this command.

```sh
RESULTS="$(mktemp -d)"
for size in 0.6B 1.7B; do
  rev="$(PYTHONPATH=src python3 -c 'import sys; from experiments.retelling.study import MODELS; print(MODELS[sys.argv[1]]["revision"])' "$size")"
  PYTHONPATH=src python3 -m experiments.retelling.predict "$size" "$SNAPSHOTS/$rev" \
    > "$RESULTS/retelling-$size.json"
done
```

Each model produced 128 unedited responses, 36,348 input tokens including development cases, and no length truncations. Both used the same study digest. File digests include the trailing line feed and identify this run. Numerical differences across machines can affect generation.

| SHA-256 input | Digest |
| --- | --- |
| Bound study | `c6a84f74109a5f804e7bcd2c51ccd32cdcad18d0d5ef343afe40a89f62b120c9` |
| 0.6B archive | `b579b130dbb0540de51204c8a67f0defcebe84b5583ea878a7f66af87821053a` |
| 1.7B archive | `97d8f41068a748fed95d57588988012e0db60518ab87cafed1f6f0b6fb4fce3e` |
