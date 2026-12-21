# Did the two reviewers see the same decision?

**Matching final verdicts concealed five differences in decision history.**
Four of those pairs closed with support and one with refutation. Both
readers agreed with the release application's own calculation for all 32
synthetic pairs. A service that already has that calculation can use it directly.
The comparison adds a message that another service can check against both
pinned histories. Display computed results directly when accuracy matters.

## A failure visible to only one reviewer

In the [visible recovery case](cases.py), QA and release each received the
same six records. Both saw the approval and the passing checkout test. QA saved
the failing mobile rerun, then saved its withdrawal when the team traced the
rerun to another build. Release saved the failure and withdrawal together. At
the second save QA saw a refutation. Release still saw support. Both closed
with the same active evidence and verdict.

If release lost the record of intermediate saves, the outcome is uncertain.
Even a visible difference in the remaining sequences cannot resolve that
gap. A difference in the closing states still establishes a difference for
that particular question.

## What the 32 pairs measured

The [application baseline](cases.py) knows the rules of this release desk.
It rebuilds the full active facts after each save, evaluates the release
conditions and compares successive distinct states. The general reader
compares the net edits to relevant facts and the sequence of verdict
changes separately. Both start empty. They align changes by their order
within each sequence. The first observed difference has a local save number
on each side where a change exists. There is no shared clock.

| History | Different | Same | Uncertain |
| --- | ---: | ---: | ---: |
| Active evidence | 19 | 8 | 5 |
| Verdict | 12 | 14 | 6 |

The two closing receipts matched in 20 pairs and the two closing verdicts
matched in 25. Twelve pairs had identical writer records. Publication groups
differed in 25 pairs. These counts overlap. For example, an extra heartbeat
can shift a save number while leaving both decision histories intact.
Changing the text of a withdrawal can alter that writer's chain without
changing any active assertion at a visible endpoint.

The [study](__init__.py) compares two shortcuts with the application labels.
A closing check uses just the final receipt for evidence or the final verdict
for the decision. An inventory check reports a difference if either side
lacks a record or if any shared ID carries incompatible records.

| History | Method | Correct / 32 | False matches | False alarms | Definite despite uncertainty |
| --- | --- | ---: | ---: | ---: | ---: |
| Evidence | Closing receipt | 20 | 7 | 0 | 5 |
| Evidence | Inventory | 15 | 6 | 6 | 5 |
| Evidence | Checked comparison | 32 | 0 | 0 | 0 |
| Verdict | Closing verdict | 21 | 5 | 0 | 6 |
| Verdict | Inventory | 12 | 4 | 10 | 6 |
| Verdict | Checked comparison | 32 | 0 | 0 | 0 |

Python matched the application's record counts and first IDs, first
publication difference, evidence and verdict outcomes and cited changes
for all 32 pairs. Node independently reproduced every packet. Each reader
rejected 539 altered messages and 64 wrong pins, or **603 refusals**.

The 32 canonical JSON packets took **36,514 bytes** in addition to the
journals. The reports cited **128 of 289** record appearances, four per
report on average and at most 13. We counted each desk and record ID once
per report across every section, including both groups at the first
publication difference. Validation still reads both histories. These
counts measure neither review time nor how much evidence a person needs
to inspect. A citation identifies a record to check and does not establish
a single cause.

Exchange digest `c21e21e614a0d9cfe46985909cafdcaf743d49ddd6fed487e4fd597fd14314f6`.

## Additional checks with both directions

The [matrix](matrix.py) takes each desk's 20 distinct pins in first
appearance order, crosses every QA history with every release history and
reverses each pair. This supplementary check reuses the same fixtures and
includes the original comparisons. It provides 800 ordered checks of the
implementations on a single policy. No models ran on the expanded matrix.

* The application and both readers agreed on all 800 comparisons. Each
  reader rejected 1,600 wrong pins. This run omitted other packet alterations.
* 204 comparisons had equal closing receipts and 192 contained a gap.
  Evidence histories were different in 688 comparisons, the same in 52 and
  uncertain in 60. Verdict histories were different in 534, the same in 148
  and uncertain in 118.
* The reports cited 4,350 of 7,480 record appearances and took 1,016,374
  bytes. The SHA-256 of the canonical packets, each followed by one LF, was
  `4c9ce6c5a705dcba01763843304c9f9bf97afe44f2f7ae2f71b9314b8a0bbd80`.

## Could a small model report the correct field?

The [frozen plan](PLAN.md) asked about evidence and verdict separately for
the original 32 pairs. We rotated the order of the three permitted words
across three presentations per question. Each model generated up to eight
tokens without a constrained decoder, tools or retries. The log requires
calculation from saved records and release rules. The trusted template
gives both answers in ordinary text.
The checked view gives those same answers as two JSON fields after local
verification. The model never receives the full comparison packet in that
view. Returning the computed field directly would be correct on all 192
presentations for either calculated view.

| Qwen3 MLX 4-bit | Input | Exact / 192 | Evidence / 96 | Verdict / 96 | All six correct / 32 | Labels differ / 42 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 0.6B | Log | 81 | 45 | 36 | 0 | 18 |
| 0.6B | Template | 118 | 51 | 67 | 8 | 22 |
| 0.6B | Checked JSON | 136 | 69 | 67 | 8 | 28 |
| 1.7B | Log | 68 | 25 | 43 | 6 | 18 |
| 1.7B | Template | 140 | 86 | 54 | 14 | 39 |
| 1.7B | Checked JSON | 152 | 75 | 77 | 20 | 27 |

Both models had more exact answers with JSON overall. **The 1.7B result
reversed on the seven pairs where the two fields differed.** It read the
requested field correctly on 39/42 presentations with text and 27/42 with
JSON. Six of these pairs had different evidence and the same verdict. One
had different evidence and an uncertain verdict. No pair had the reverse
arrangement of those labels.

| Model | Input | False matches / 93 | False alarms / 66 | Definite despite uncertainty / 33 | Invalid / 192 | Input tokens | Output tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6B | Log | 31 | 45 | 32 | 3 | 60,690 | 390 |
| 0.6B | Template | 42 | 0 | 32 | 0 | 10,176 | 385 |
| 0.6B | Checked JSON | 24 | 0 | 32 | 0 | 9,666 | 385 |
| 1.7B | Log | 86 | 5 | 33 | 0 | 60,690 | 384 |
| 1.7B | Template | 24 | 0 | 23 | 5 | 10,176 | 399 |
| 1.7B | Checked JSON | 6 | 6 | 28 | 0 | 9,666 | 389 |

The scorer requires a normal stop and a single complete label after
trimming whitespace and folding case. All invalid responses contained
Markdown around `same`.
On the 33 presentations requiring uncertainty, JSON yielded only one
correct answer for 0.6B and five for 1.7B. With text the 1.7B model also
gave five correct uncertainty answers. Its five invalid responses account
for the lower number of definite errors on this subset.

**Repeated prompts matter.** We generated one greedy answer for each of
252 distinct prompts per model and reused answers to identical prompts.
Token counts above include repetitions. The 192 log presentations had
distinct prompts. Each calculated view had just 30 distinct prompts from
five combinations of labels, two questions and three word orders. In an
exploratory count giving each distinct prompt equal weight, text and JSON
tied at 20/30 for 1.7B. For 0.6B text scored 17/30 and JSON 19/30.

These are related examples from a single synthetic application. They do
not measure production error rates, timing, customer demand or how other
models respond. The log also asks for more work, so the comparison cannot
isolate the effect of format from the effect of computing the answer first.

## Reproduce from the repository root

Use Bash, Python 3.12 and Node.js 22 or 26. These checks require no model.

```bash
set -euo pipefail
export PYTHONPATH=src
python -m experiments.journal_comparison
python -m experiments.journal_comparison.matrix
stamp=$(python -m experiments.journal_comparison.language)
test "$stamp" = 8bf30baa74a582251208e8f6813e142633d3783e8a8c3dabc928db92381476b5
```

For offline generation use the same shell on Apple silicon with
`mlx==0.32.5`, `mlx-lm==0.32.2` and `transformers==5.27.1`. Set each
variable to the existing local snapshot directory named by its revision.
The [predictor](predict.py) verifies the assets and versions before
generation. Keep predictions outside Git.

| Variable | Checkpoint | Revision |
| --- | --- | --- |
| `QWEN_06B` | Qwen/Qwen3-0.6B-MLX-4bit | `173234aa840d113125e9f2271100ddbaf16c9620` |
| `QWEN_17B` | Qwen/Qwen3-1.7B-MLX-4bit | `21457c6f51ed54a7c16e988c0844db973815c137` |

```bash
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
out=$(mktemp -d)
for size in 0.6B 1.7B
do
  if [[ "$size" == 0.6B ]]
  then
    snapshot=$QWEN_06B
  else
    snapshot=$QWEN_17B
  fi
  python -m experiments.journal_comparison.predict -- "$size" "$snapshot" "$stamp" > "$out/$size.json"
  python -m experiments.journal_comparison.score -- "$out/$size.json"
done
```

For the exploratory count, run this on the saved predictions. It uses
the [same labels and validity checks](score.py) as the primary analysis.

```bash
python - "$out" <<'PY'
import json
import sys
from pathlib import Path
from experiments.journal_comparison.language import VIEWS, schedule
from experiments.journal_comparison.score import read

tasks = schedule()
for size in ("0.6B", "1.7B"):
    archive = json.loads((Path(sys.argv[1]) / f"{size}.json").read_bytes())
    answers = read(archive, tasks)
    for view in VIEWS:
        gold = {t.key: t.gold for t in tasks if t.view == view}
        print(size, view, sum(answers[k][0] == v for k, v in gold.items()), len(gold))
PY
```
