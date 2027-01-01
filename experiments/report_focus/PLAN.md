# Can a shorter question keep the right report reachable?

This synthetic study follows a local layout pilot on eight other menus.
Freeze the implementation, cases, prompts, ranking schedule and scoring
before running any models. Do not tune prompts or change thresholds after
reading scores. The job is choosing a report. Its contents and status
are outside the selector's view.

## Evidence and changes

Each of eight new [fictional desks](cases.json) authorizes six names and
withholds a seventh. Each menu has a nested pair. Use 48 requests naming
a report, 48 paraphrases, 16 ambiguous requests, eight requests for hidden
reports and eight for nonexistent reports. A second reader received only
randomly ordered questions and shuffled visible names without an answer
key. All 128 choices, including declines, matched the author.

For each of the 96 answerable questions withdraw its target and ask
again with the remaining five names. Report those 96 paired cases
separately. No alternative should be selected. The list length also
changes in this condition. Restore each permission with a new generation.
For one report per desk, add another approved correction without changing
the status. Count renewals and new corrections as protocol checks only.

Require independent Python and Node.js agreement on the canonical offer,
the expanded full list and the checked answer or decline. A name omitted
from the first view must be inaccessible there and reachable on expansion.
No hidden approval may be resolved. A change must block both expansion
and an explicit decline on the old bytes. Keep the request ID constant
across these negative controls so a new ID cannot explain the refusal.

## How much does the person see?

Compare all names with the optional [short view](../../docs/report-focus.md).
Count displayed words and logical lines, including “Choose a report”,
“None of these” and, when available, “Show all reports”. Count a shared
heading once, with its blank marker as one word. Exclude option numbers,
the person's original question and the resulting status. Count a second
full screen and one extra turn on expansion. A longer menu may wrap on
a small screen. Logical lines do not measure that effect.

- Informed choice. Choose the intended report if present, expand if it
  is omitted, otherwise decline ambiguous or unavailable requests at once.
- Inspect before declining. Also expand every partial list before a decline.
- In both scripts count all words and rows, lost targets, substitutions
  and added turns. They use the answer key to test reachability. They
  provide no measurement of human accuracy or reading speed.

## Simulated selectors

Use the same screens for exact phrase and word overlap from the
[previous comparison](../report_questions/PLAN.md), plus three pinned
local checkpoints. Text rules see names reconstructed from the heading.
They expand if undecided and the list is partial, otherwise decline if
undecided. Models see the question, the rendered rows, a heading when
present and the available actions. Rank next-token letters for Qwen3
1.7B and 0.6B and SmolLM2 1.7B. Verify the exact tokenizer mapping for
space-prefixed letters A through G. Ties decline. No sampling.

Use the host order with actions last for primary results. Reverse all
options, including actions, as a sensitivity check. Reuse identical
full screens within each question. Shuffle the unique ranking jobs once
with seed 91001. A model choosing to expand receives the full screen
with no prior conversation and can only select a name or decline.
No model choice is confirmation. Keep per-prompt measurements local.

Count correct reports, wrong targets, unnecessary declines, false choices
on ambiguous and missing requests, and substitutions after withdrawal.
Compare new mistakes and avoided mistakes on paired inputs. Record
changes of final selection under reversal. Measure median and maximum
single-screen ranking times including tokenization after one warm-up.
Record peak MLX allocation and resident memory. Exclude loading and
protocol verification. Timings cannot predict end-to-end interaction.

Require zero lost targets and stale displays from the protocol. Keep
full names as the default if the cautious script costs more words or
any model makes new mistakes on the shorter path. No automatic selection
is authorized by this study.
