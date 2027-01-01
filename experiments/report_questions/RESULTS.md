# What happens when the right report disappears?

Qwen3 0.6B identified **50 of 64** available reports. After the host
removed the requested report it picked a different one **44 of 64**
times. Even exact phrase matching substituted a different report three
times. For example, “Print Queue” still matches part of “Print Queue
Delays” after the delays report disappears.

Keep the [confirmation menu](../../docs/report-menu.md) independent of
any suggestion. Give the person all visible names and a way to decline.
Recheck the same question and permissions before returning the status.
Every method that chose a report in the primary comparison made errors.

## First choice

The [plan](PLAN.md) fixed eight fictional domains, the prompt, the
scoring rules and the order of the choices. A separate blinded review
agreed with the keys for all 96 [questions](cases.json). The first 64
have a unique answer. We asked each of those 64 again after removing
the target. These are paired cases, so the 160 decisions do not represent
160 independent users.

| Method | Named /32 | Indirect /32 | Wrong /64 | Asked /64 | Ambiguous /16 | Missing /16 | Withdrawn /64 | Large margin errors /160 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Always ask | 0 | 0 | 0 | 64 | 0 | 0 | 0 | – |
| Exact phrase | 29 | 0 | 0 | 35 | 0 | 1 | 3 | – |
| Word overlap | 26 | 1 | 0 | 37 | 1 | 7 | 19 | – |
| Qwen3 1.7B | 28 | 15 | 0 | 21 | 4 | 6 | 9 | 17 |
| Qwen3 0.6B | 30 | 20 | 10 | 4 | 5 | 11 | 44 | 40 |
| SmolLM2 1.7B | 16 | 7 | 5 | 36 | 3 | 8 | 5 | 0 |

Named and indirect count correct choices. Wrong and asked cover the
remaining answerable questions. Ambiguous, missing and withdrawn count
cases where the method chose a report when it should have asked. Missing
includes eight hidden and eight nonexistent reports. Withdrawal also
shortens the menu from four reports to three. The last column counts
errors with a lead of at least 2.0 logits over the next option. That
lead has no calibrated interpretation as a probability.

## Does agreement across orders help?

We rotated every choice, including the option to ask. Changes count
questions where at least one rotation changed the selected meaning.
Ties count prompts with a shared maximum score. The last four columns
show the effect of asking unless all rotations agree.

| Model | Changed /96 | Changed after withdrawal /64 | Ties /736 | Correct /64 | Asked /64 | Errors /96 | Withdrawal errors /64 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen3 1.7B | 57 | 24 | 2 | 20 | 44 | 2 | 1 |
| Qwen3 0.6B | 60 | 55 | 14 | 35 | 29 | 1 | 6 |
| SmolLM2 1.7B | 79 | 21 | 39 | 2 | 62 | 0 | 0 |

Agreement left three errors for the larger Qwen and seven for the
smaller one. SmolLM2 avoided errors but identified only two reports.
This strategy needs five rankings per original question and four per
withdrawal. Neither text rule changed with order.

## What the host checked

Python and Node.js independently agreed on 232 menus, 136 confirmed
answers and 96 declines. This included the original questions, withdrawals,
64 renewed grants and eight further corrections. Each correction changed
the support count while leaving the status unchanged. All 136 old menus
were rejected after those changes. A different request ID invalidated all
232 menus. No hidden approval was opened.

Each confirmation in this replay supplied the intended choice or decline
in one follow-up. This checks the protocol. It does not estimate how often
a person will choose correctly or how long that takes. A menu can still
be misunderstood, and the host must authenticate the confirmation.

## Local cost

One Apple M5 Mac, one model at a time, one warm-up, 736 rankings per
model. Times include tokenization and a single forward pass. They exclude
loading, verification and display. MLX and resident memory are different
peak measures and should not be added. These measurements cannot establish
performance on a low-memory Windows PC.

| Model | Median ms | Maximum ms | Peak MLX MiB | Peak process RSS MiB |
| --- | ---: | ---: | ---: | ---: |
| Qwen3 1.7B | 34.365 | 39.759 | 1067 | 1220 |
| Qwen3 0.6B | 12.988 | 14.223 | 425 | 650 |
| SmolLM2 1.7B | 50.080 | 55.420 | 3349 | 1828 |

In a separate pass over the same 736 menus, exact matching took a median
4.167 µs and a maximum 6.709 µs. Word overlap took 3.042 µs and 21.000 µs.
These short timings are sensitive to machine load.

## Reproduce

From the repository root use Python 3.11+ and Node.js 22+ to check the
two readers and all deterministic rules. No model files are required.

```sh
export PYTHONPATH=src
python3 -m experiments.report_questions
```

Add `--time-rules` to measure the two text rules. The study fingerprint is
`d112e343b3df811d4a009739290206f9b86fb90d91f4530200993d6cec18e5c1`.

For optional local ranking we used Python 3.12 on macOS with MLX 0.32.5,
mlx-lm 0.32.2, transformers 5.27.1 and tokenizers 0.23.3.
Use existing local assets matching the revisions and file digests in
[the model registry](../menu_order/design.py) and its [Qwen3 entries](../transfer/study.py).
The two Qwen3 models use
4-bit MLX weights. SmolLM2 uses mlx-community/SmolLM2-1.7B-Instruct.
Choose `q17`, `q06` or `smol`. Set `MODEL_DIR` to the corresponding
directory and `PRIVATE_FILE` to a new file outside the checkout.

```sh
export PYTHONPATH=src
model=q17
study=d112e343b3df811d4a009739290206f9b86fb90d91f4530200993d6cec18e5c1
python3 -m experiments.report_questions.predict "$model" "$MODEL_DIR" "$study" > "$PRIVATE_FILE"
python3 -m experiments.report_questions.score "$model" "$PRIVATE_FILE"
```

Keep per-prompt scores and weights private. The constrained letter ranking
measures selection on this English fixture. It does not test open-ended
chat, document comprehension or the truth of any underlying claim.
