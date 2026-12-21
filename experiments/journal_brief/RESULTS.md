# Release review results

**Show the checked result directly.** Both the trusted application and the verified
brief identified all 24 scripted histories. Both local models selected A on every
prompt, even when the correct description moved. The [frozen comparison](PLAN.md)
found no accuracy advantage for any input format.

## What changed between passing checks?

Four release desks each ran the [same six scenarios](cases.py). The opening and
closing verdicts alone exposed four unresolved failures. Calling the 20 equal
endpoints steady would be right only four times. It would miss eight visible
recoveries (four after an approval replacement), four approval changes alone
and four gaps. A gap leaves the intermediate verdict unknown. The same failure
and withdrawal records could occur in one atomic save, in two visible saves or
across a gap.

* The brief agreed with the direct application on all 24 comparisons, including
  change positions, gaps, assertion IDs and withdrawal IDs. Both paths can render
  the right description for 24/24 cases without inference.
* Python and Node produced identical packets for 24/24 histories. Each reader
  rejected the same 272/272 invalid checks, comprising 224 altered messages and
  48 incorrect opening or closing pins.
* Full brief packets totaled 17,288 bytes versus 6,666 bytes for ordinary inline
  journal updates (2.59 times as large). A verifier already needs the trusted
  closing journal. The inline update brings a reader from the opening to that
  closing state. The brief adds review context and costs extra bytes.

The exchange digest was `59f7cb8f302d1223847cf121e220e6e08f33638338599b090b5548f236f692bd`.

## Can a policy engine do the same calculation?

Yes. In a separate [Open Policy Agent comparison](OPA.md), a Rego policy
using the saved records and PremiseWire both matched all nine application
fields for these 24 histories and 552 variations in how the saves were grouped.

## Can a model report the right history?

Results below apply **separately** to Qwen3 0.6B and 1.7B, both MLX 4-bit.
Each row covers 24 histories with six cyclic menu rotations apiece. Token counts
include the instructions, input, menu and chat framing.

| Input | Exact | Correct in all six orders | Mean input tokens | Total input tokens |
| --- | ---: | ---: | ---: | ---: |
| Saved event log | 24/144 | 0/24 | 256.67 | 36,960 |
| Application template | 24/144 | 0/24 | 164.50 | 23,688 |
| Verified brief fields | 24/144 | 0/24 | 190.33 | 27,408 |

Each model used 88,056 input tokens. For each row, A won 144 times and B through
F won zero times. Every description occupied A once per history, so this fixed
choice scores exactly 1/6 (16.7%) and fails 120/144 times. The rotations are
correlated. They reveal sensitivity to menu position and add no new histories.

Error counts overlap. The following counts apply to each input for each model.

| Error | Affected prompts / eligible prompts |
| --- | ---: |
| False assurance despite a visible or unresolved failure or a gap | 32/96 |
| Unnecessary escalation on a steady pass or approval replacement alone | 32/48 |
| Missed approval replacement | 32/48 |
| Missed gap | 20/24 |
| Wrong current verdict | 40/144 |

The verdict errors included 20/24 failing checks called passing and 20/120
passing checks called failing.

The [prompt generator](language.py) presents computed answers in the template
and selected JSON fields. The log requires interpreting the events. This design
cannot separate computation from representation. The [predictor](predict.py)
chooses the highest next-token score among A–F with ties going to the earliest
letter. There is no abstention, free generation or retry. The archives retain
choices and token counts, so they cannot establish confidence or explain the
fixed choice. These synthetic tests do not estimate customer error rates or
performance on other models or prompts.

## Reproduce from the repository root

Use Bash, Python 3.12 and Node. The first block needs no model.

```bash
set -euo pipefail
export PYTHONPATH=src
python -m experiments.journal_brief
stamp=$(python -m experiments.journal_brief.language)
test "$stamp" = 7a2686e9ef1ca12c58970dbb2b938adeab4abe17bb7ca0b06384373eec3795d0
```

For local inference use the same shell on Apple silicon with `mlx==0.32.5`,
`mlx-lm==0.32.2` and `transformers==5.27.1`. Set `QWEN_06B` and `QWEN_17B`
to the existing snapshot directories named by the revisions below. The predictor
checks package versions and asset hashes. Keep the raw predictions outside Git.

| Variable | Local checkpoint | Revision |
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
  python -m experiments.journal_brief.predict -- "$size" "$snapshot" "$stamp" > "$out/$size.json"
  python -m experiments.journal_brief.score -- "$out/$size.json"
done
```
