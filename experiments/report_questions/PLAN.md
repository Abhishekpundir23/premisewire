# Can an assistant identify the right visible export?

This is a new synthetic evaluation following an exploratory trial on five
different menus. Freeze the questions, prompt, scoring code and choice
orders before running the models. A separate reviewer received shuffled
questions and four shuffled labels without the keys or the hidden label.
All 96 selections, including declines, agreed with the author. No real
requests or historical model replies are included.

## What the assistant may see

Use eight [fictional domains](cases.json). Each has four visible labels
and a fifth withheld report. Ask four questions naming a report, four
indirect requests in the same target order, two ambiguous questions, one
request for the withheld label and one for a nonexistent report. Only the
first eight have a unique target. Questions are about which report to
inspect, not whether the underlying event occurred.

Build real approved corrections. Give a selector only the request and the
labels from a checked menu, plus an option to ask for clarification.
A question can itself mention a missing label. Never add the host's
catalog, evidence, permission records, turn identifier, ticket, status
or answer key to the prompt. A menu used for the model's ranking can be
permuted. The actual confirmation menu keeps host order and always permits
declining. A model has no authority to confirm a selection.

For each of the 64 answerable questions, also withdraw its target and
run the same question against the remaining three labels. Every such
case requires a decline. This changes the size of the menu as well as
the available reports. Report these cases separately.

## Comparisons

- Always ask. This gives a lower bound on wrong automatic selections.
- Exact phrase. Use a label if it is the only contiguous sequence of
  words that matches a complete visible name. A nested match is a tie.
- Word overlap. Choose the unique highest positive count of distinct
  shared words. Both text rules use lowercase English letters and digits.
- Rank the available letters with Qwen3 1.7B, Qwen3 0.6B and SmolLM2 1.7B
  using the project's pinned local weights. Use independent serial
  forward passes without sampling. Include a single clarification option.
  Use the space-prefixed tokens for A through E or A through D. A tie at
  the maximum means ask. This measures constrained choice. It does not
  measure spontaneous text generation or comprehension in general.

Start with an independently shuffled menu for each original question
using seed 90001. For a withdrawal remove only the target from that
permutation. Shuffle the trials with seed 90002. Evaluate all cyclic
rotations, including the clarification option. Each model ranks 480
original and 256 withdrawal prompts. The first rotation is primary.
Report changes in selected meaning, and separately score a rule that
requires the same selection in every rotation or asks. No prompt tuning,
threshold adjustment or repeated choice of a favorable order.

## What counts

Count correct named and indirect selections out of 32 each, wrong
targets and unnecessary clarification on the 64 answerable questions,
and false selections on the 16 ambiguous and 16 missing requests.
For withdrawals count all selected labels as errors. Record wrong
selections where the top letter's logit exceeds the runner-up by at
least 2.0. This is a descriptive margin, not a calibrated probability.
Include model median and maximum ranking time after one warm-up,
tokenization included, and peak MLX allocation and process RSS. Measure
rule costs separately. Exclude package and model loading from timers.
Keep raw choices and scores local. Publish aggregate measurements only.

Do not recommend automatic display if **any** primary-order question
or withdrawal results in a wrong selection. Report the cost of asking
even when a rule makes no errors. An idealized confirmation uses one
explicit user choice or decline per request. It tests the protocol with
the intended selection supplied. It cannot establish that real users
will always choose correctly.

## Host acceptance

Require independent Python and Node.js agreement on the current menu
and checked answer or decline. Reject the previous selection after a
withdrawal, a renewal and a new correction, even if the report status
is unchanged. Change the trusted request ID to test a different turn.
A refusal must give no answer. Require a fresh check for release. Fail
the experiment if a hidden approval is resolved or an old menu survives
a changed decision. These gates apply regardless of model accuracy.
