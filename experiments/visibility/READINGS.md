# Does batching hide mistakes in model readings?

We replayed the [archived Qwen3 predictions](../transfer/RESULTS.md) from 60 synthetic cases. The original prompts and labels stay fixed. The only change is when the receiving system publishes a decision. We compare every original report, pairs of original reports and a single final publication.

| Model and answer order | Invalid or abstained | All singles correct | All pairs correct | Final correct | Pairs with early false support despite correct ending | Same four pair findings with a wrong verdict sequence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6B primary | 8 | 13 | 16 | 22 | 2 | 13 |
| 0.6B rotated | 1 | 15 | 19 | 23 | 0 | 9 |
| 1.7B primary | 16 | 29 | 29 | 30 | 0 | 1 |
| 1.7B rotated | 12 | 27 | 27 | 30 | 0 | 4 |

Each number counts cases out of 60. Invalid or abstaining histories earn no credit. A last odd report is published alone. A skipped reading emits no event. We keep its position when grouping the original reports, carrying the prior verdict forward if a whole group is skipped. Answer order refers to prompt options. Report order is fixed.

With the smaller model's primary readings, checking only the ending would credit 22 cases. Six had an incorrect verdict at a paired publication, including two that supported an action early. Thirteen cases had identical answers to all four history questions despite a wrong verdict sequence. A receiver checking an action should inspect the actual verdict at the relevant publication. A summary about changes, returns, conflict and evidence alone can match even when the decisions differ.

Pairs give fewer opportunities to observe an error. The model supplied precisely the same readings throughout. The [scorer](readings.py) checks each published verdict against a dictionary interpreter, the corresponding full receipt and the single-report timeline at that original position. It checks each set of findings independently. This retrospective analysis reuses a small fixed corpus and two four-bit local models. The rows overlap. It cannot establish a model ranking or a benefit to delaying decisions.

Run from a checkout with Python 3.11–3.14. No new inference or model download is needed.

```sh
PYTHONPATH=src python3 -m experiments.visibility.readings
```

The canonical results including the final line feed have SHA-256 `e7ca16572c2e506e2e6acba73f144ea6f81581af633216a87165efeceef48465`. See the [single-report study](../changes/READINGS.md) for direct prompt scores and individual cases.
