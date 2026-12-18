# Can the model carry the right reference?

**The choice of parser changed the result.** Under the original exact wire rule, Qwen3 1.7B succeeded on both menu orders for 8 of 12 requests with local aliases and none with full references. Every one of its 24 full references had the right characters. The model added JSON spacing. A separate replay that accepted that spacing delivered all 24. This finding came from inspecting failures and needs replication on new cases.

## Frozen comparison

The [plan](PLAN.md), runner, cases, receiving code and scorer were committed as `623dee1e893a47258bf51dbabf7d8a1ac7ff36b6` before either model ran. Each pinned local 4-bit checkpoint saw 96 independent prompts exactly once. Each prompt had 58 to 131 tokens. Both tokenizers produced 7,816 total input tokens per model. The request names a field explicitly. The model selects a one-element array from two labeled choices. Reversing their order tests whether the model can handle both presentations.

The six held-out desks cover all six directions among three status values. Each desk contributes a status and an expired receipt. Each field is requested twice, once per menu order. Correct answers must match the allowed canonical bytes with at most one final LF. A valid alternate entry counts as a wrong choice. Everything else is invalid. The receiving host independently selects the slot. All incorrect replies were withheld.

| Model | Offered array | Exact / 24 | Status / 12 | Expiry / 12 | Wrong choice | Invalid | Both orders / 12 | Truncated | Input tokens | Generated tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.7B | Literal | 15 | 9 | 6 | 0 | 9 | 4 | 0 | 1,412 | 299 |
| 1.7B | Reference | 0 | 0 | 0 | 0 | 24 | 0 | 0 | 3,064 | 998 |
| 1.7B | Alias | 20 | 11 | 9 | 0 | 4 | 8 | 0 | 1,404 | 111 |
| 0.6B | Literal | 0 | 0 | 0 | 0 | 24 | 0 | 0 | 1,412 | 266 |
| 0.6B | Reference | 11 | 6 | 5 | 0 | 13 | 0 | 12 | 3,064 | 1,238 |
| 0.6B | Alias | 12 | 6 | 6 | 0 | 12 | 0 | 0 | 1,404 | 174 |

The primary paired comparison had eight alias-only wins, zero reference-only wins, zero joint wins and four joint failures. The 1.7B alias arm cleared the threshold for further testing under the original contract. On 0.6B neither presentation succeeded across both orders on any request. Every accepted reference or alias from that model came when the requested entry was second.

On the two development desks the larger model's literal, reference and alias arms scored 4, 0 and 4 out of 8, with 1, 0 and 1 paired successes. The smaller scored 0, 4 and 4 with zero pairs. Across development and held-out inputs 74 of 192 replies passed, with no incorrect release. The fixed host directly supplied both correct values on all eight desks without a model.

## Exploratory spacing replay

We preserved every original answer and the frozen scorer. The [separate replay](spacing.py) lets each method accept only ordinary JSON whitespace outside strings. References use the opt-in [model adapter](../../src/premisewire/review_draft.py) and the original exact resolver. A letter still expands through the original host menu. A literal must match the current host value. All remaining checks stay in place.

| Model | Literal replies · pairs | Reference replies · pairs | Alias replies · pairs |
| --- | ---: | ---: | ---: |
| 1.7B | 15/24 · 4/12 | 24/24 · 12/12 | 23/24 · 11/12 |
| 0.6B | 0/24 · 0/12 | 11/24 · 0/12 | 12/24 · 0/12 |

The larger model also gained eight reference replies and three aliases on the development split. The only change to the original experiment is how existing replies are read in this second analysis. One order-sensitive result can reverse the ranking in this small sample. There is no evidence here for general superiority of either representation. The aliases use fewer tokens but require a host to keep and correctly bind a temporary menu. Never use a bare letter outside that exchange.

All receipts in this experiment expire. A constant false value can be correct without any reading ability. Tasks repeat labels and histories, and the selected field is supplied. The results say little about choosing a question, explaining a correction or making a live decision. For production design, [the scripted handoff](../review_refs/RESULTS.md) covers stale tickets and permissions separately.

## Reproduce

With `$RESULTS` pointing to the local prediction archives, run on Python 3.11–3.14 from this checkout.

```sh
export PYTHONPATH=src
for size in 0.6B 1.7B; do
  python3 -m experiments.ref_copy.score "$RESULTS/refs-$size.json" --details
  python3 -m experiments.ref_copy.spacing "$RESULTS/refs-$size.json"
done
```

To generate new predictions use a clean export of the design commit with the [pinned environment](PLAN.md#fixed-design) and verified local snapshots at `$SMALL` and `$LARGE`. Return to the current checkout to run the second analysis. Generation can depend on runtime and hardware. Compare file hashes separately from the study fingerprint.

```sh
export PYTHONPATH=src HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
RESULTS="$(mktemp -d)"
python3 -m experiments.ref_copy.predict 0.6B "$SMALL" > "$RESULTS/refs-0.6B.json"
python3 -m experiments.ref_copy.predict 1.7B "$LARGE" > "$RESULTS/refs-1.7B.json"
```

| SHA-256 | Digest |
| --- | --- |
| Study | `119022136811cfefba841e5e07226f014a80aea99de165669861cf56c998131c` |
| 0.6B archive | `08bd472c29d89416bc14d6838d3a72ecea13bd4c5c7984aa50ded60af8870a7e` |
| 1.7B archive | `8a27ef733a5233bb28c2fd31ffdcae4405cf608491e06f00f93d0a0f4a03901b` |
