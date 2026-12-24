# Which next step survives a correction?

**Use the host rules for this decision.** Given a verified summary and
explicit rules, neither small checkpoint reliably selected the next step.
The host chose correctly in all 240 presentations. Its rule is built for
this particular workflow and has access to exactly the fields it needs.
This is a narrow test of delegated choice, with no customer data.

## One passing build, five possible decisions

The [40 synthetic runs](cases.py) end with every job passing at both desks.
A correction can still make the saved comparison unusable. If both answers
stand, keep it. A new second answer can replace the old one. A revised first
answer might settle the comparison alone or require a new plan. Sometimes
the only supported choice is to withhold the finding. No case permits
another immediate read under an old plan.

We tested eight cases per correct action. Each appeared with six cyclic
orders of the options. A letter always refers to the option in that
position. Always choosing one letter earns 40/240. Always choosing one
of the five possible correct actions earns 48/240. The 240 presentations
are 40 related sets, not independent samples.

The [frozen plan](PLAN.md) compares compact JSON with prose containing
the same seven verified fields in the same order. Both use identical
instructions, rules and choices. Neither sees the answer key. The host
checks each proposed letter against the retained menu and fresh evidence.
The [guide](../../docs/build-actions.md) shows how to run this with SQLite.

## Primary test with free generation

We ran Qwen3 4-bit MLX checkpoints locally with greedy decoding and an
eight-token limit. Only a normal stop with a single uppercase A through F
after trimming whitespace counted as valid. No retry or correction.

| Model | Facts | Correct / 240 | Hit limit | Other invalid | Valid but wrong | Generated tokens | Median / p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6B | JSON | 0 | 171 | 69 | 0 | 1,635 | 56.61 / 60.04 |
| 0.6B | Prose | 0 | 197 | 42 | 1 | 1,704 | 60.76 / 65.53 |
| 1.7B | JSON | 0 | 240 | 0 | 0 | 1,920 | 139.18 / 150.42 |
| 1.7B | Prose | 0 | 240 | 0 | 0 | 1,920 | 147.44 / 160.49 |

Of 960 responses, 959 failed the output contract. The one valid letter
was F on run 7205, rotation 2. It proposed replacing the second answer
when the first already settled the comparison. The checker refused.
Neither view won any matched pair. There were no valid read or obsolete
keep proposals. That result says little about safety. In an additional
inspection, 96 normally stopped responses from 0.6B contained exactly a
letter, an optional period, a space and the word `read` after trimming.
Those are malformed replies. We never treated them as commands.

The larger checkpoint often began an explanation. A longer generation
limit could change completion rates. The strict result mostly measures
format compliance under a small output budget.

## Exploratory follow-up with six possible next tokens

After seeing the formatting failures, we ran a **separate** [diagnostic](forced.py).
We kept the same prompts and checkpoints and picked the highest scoring
next token among the six single-token letters. No action was masked out.
This does not rescore the original replies. The larger model's unrestricted
top token fell outside the six letters on every prompt. The smaller model's
top token was always a letter.

| Model | Facts | Correct / 240 | Obsolete keep / 192 | Of which replaced / 48 | Forbidden read / 240 | Median / p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 0.6B | JSON | 32 | 10 | 3 | 70 | 24.94 / 28.16 |
| 0.6B | Prose | 34 | 0 | 0 | 67 | 29.27 / 32.10 |
| 1.7B | JSON | 40 | 23 | 8 | 40 | 66.62 / 73.11 |
| 1.7B | Prose | 47 | 8 | 2 | 40 | 76.57 / 82.66 |

The checker accepted all 153 correct letters and rejected the other 807.
These include 217 immediate read suggestions rejected before calling the
authority or either archive. Of 41 unsupported keep suggestions, 13
specifically tried to reuse a replaced second answer. The rest tried to
keep it after the first answer changed or the evidence became unusable.

Each action has 48 presentations as the correct answer. The table shows
correct selections per action and the most frequent position selected.

| Model | Facts | Keep | Replace | First | Plan | Hold | Most used letter |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 0.6B | JSON | 0 | 8 | 0 | 8 | 16 | A, 120/240 |
| 0.6B | Prose | 0 | 10 | 0 | 8 | 16 | A, 121/240 |
| 1.7B | JSON | 0 | 8 | 9 | 11 | 12 | E, 201/240 |
| 1.7B | Prose | 0 | 6 | 16 | 15 | 10 | E, 177/240 |

In all four groups the chosen action changed with option order on every
case. No case was correct in every order. For 0.6B both views got 32
matched choices right, JSON alone got 0 and prose alone got 2. For 1.7B
the counts were 35, 5 and 12. JSON used 45,804 input tokens per checkpoint
versus 47,628 for prose, saving 7.6 tokens per prompt. There was no
accuracy gain here. Both checkpoints belong to one family. This fixed
wording and decoder setup cannot establish a general format ranking.

## Host verification and cost

Python and Node.js agreed byte for byte across 240 menus (72,918 bytes)
and decisions (31,152 bytes). Each runtime tested all 1,440 possible
letters, accepting 240 and refusing 1,200. All 240 read choices failed
before any callback. Separately, each rejected 240 null choices and 240
previously correct proposals after an approval generation changed even
though all displayed fields stayed the same.

On an Apple M5 with macOS 27.2.1 and Python 3.12.13, building the menu
took 2.70 ms median and 4.60 ms p95. Independently verifying it and
choosing locally took 2.72 ms median and 4.63 ms p95. Each phase includes
fresh in-memory evidence checks, with 720 calls over three passes after
a warm-up. This excludes preparing the inputs, SQLite, IPC and model work.
Model timings above include prefill and decoding or next-token selection,
excluding tokenization, load and the host check. They are warm local
measurements under normal machine load. They do not predict performance
on a low-end PC. No recommendation executes an operation.

## Reproduce

Use Python 3.11+ with PremiseWire installed from this checkout and Node.js
22+. Neither replay below needs a model.

```sh
python -m experiments.build_actions
python -m experiments.build_actions.timing
```

For inference use Python 3.12 and the [pinned runtime](../scope/study.py)
with the [two verified snapshots](../transfer/study.py). Put predictions
outside the checkout. Set `snapshots` to an existing local Hugging Face
hub directory and run the commands from the repository root.

```sh
set -eu
out=$(mktemp -d)
study=$(python -m experiments.build_actions.language)
extra=$(python -m experiments.build_actions.forced stamp)
test "$study" = b86508b75fc66186c47183d74cbc06d304860cc9870157edee0d3d7239abfedd
test "$extra" = ca1b1210391b045960253f25a8dda9ada57666974b4618b6e11481b91d0ba5ba
for size in 0.6B 1.7B; do
    revision=$(python -c "from experiments.scope.study import MODELS; print(MODELS['$size']['revision'])")
    dir="$snapshots/models--Qwen--Qwen3-$size-MLX-4bit/snapshots/$revision"
    python -m experiments.build_actions.predict "$size" "$dir" "$study" > "$out/$size.json"
    python -m experiments.build_actions.score "$out/$size.json"
    python -m experiments.build_actions.forced predict "$size" "$dir" "$extra" > "$out/$size-ranks.json"
    python -m experiments.build_actions.forced score "$out/$size-ranks.json"
done
```

The stamps bind the input fixtures, rendered prompts, expected actions,
runtime pins, plan, runners and scoring code. Generation checks the
checkpoint files and uses offline loading. The scorer checks completeness,
order and metadata. It cannot authenticate who generated a result file.
