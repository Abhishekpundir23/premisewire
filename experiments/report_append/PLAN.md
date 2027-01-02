# Does keeping the original reports in place help?

An earlier exploratory replay counted the words saved when new names
appeared below a short list. Its 96 available targets all appeared
immediately. This study uses [new fictional requests](cases.json) and
includes cases that require opening the alternatives. Freeze the cases,
layout, prompts, selector rules and scoring before running models.

## Questions

Eight desks each allow six reports and withhold a seventh. Each desk
has six direct requests, six paraphrases, two requests referring to a
different report from the one mentioned as context, two ambiguous
questions and two missing targets. A separate blinded reader saw the
144 questions and six visible names in shuffled order without the key.
All 144 choices, including declines, agreed with the author.

For each of the 112 answerable requests, remove only its target and
ask the same question again. The resulting 112 cases have five names.
They require a decline. Keep these cases separate from the original
requests. These paired comparisons cannot estimate accuracy on user traffic.

## Three paths

1. **Full** shows every permitted name in host order.
2. **Replace** starts with a [short question](../../docs/report-focus.md).
   Show all opens the entire list in host order.
3. **Append** starts with exactly the same short question. Show all adds
   the missing full names in host order under “Other reports”. The
   original heading and rows stay visible. The decline action remains
   available and the expansion action closes.

Count words and logical lines as in the [short question study](../report_focus/PLAN.md).
Count only newly displayed words and lines when appending. Include
“Other reports” and each new full name once. Count an extra turn on
either expansion. Measure how many initial report positions would move
if the host used the replacement list.

Use two scripts with the intended name known. Both expand whenever a
request has an available target outside the first view. The informed
script declines other requests immediately. The cautious script checks
the remaining alternatives before every decline. Measure lost targets,
wrong selections and extra turns separately. These scripts assume that
a reader understands the request and remembers the first rows.

## Selectors

Compare exact phrase and word overlap from the [earlier rules](../report_questions/PLAN.md)
with Qwen3 1.7B, Qwen3 0.6B and SmolLM2 1.7B using the same local weights.
The rules use reconstructed names and expand whenever undecided on a
partial screen. A tie in a model's maximum score means decline. A model
can request the remaining names. It never confirms a selection.

Rank one space-prefixed letter per displayed option. Use A through F for
names in display order, G for declining and H for expanding. Repeat with
the letter mapping reversed across all eight letters, keeping the display
order and the meaning of each control fixed. This probes letter sensitivity.
It does not isolate every source of position bias. A model sees only the
question, visible choices, heading and available actions. After expansion
it sees the entire resulting screen without the previous conversation.
The cost for a person counts only new text. The model input still includes
retained rows.

Reuse identical ranking jobs and shuffle the distinct jobs once with
seed 92001. Measure all potential expansions, even when a selector would
stop early. Report actual paths, plus a separate forced expansion control
for all partial views. This control isolates the second screen from the
choice to open it. Compare final meanings and wrong selections, including
new and avoided errors relative to replacing the list. An unnecessary
decline is reported separately from a wrong selection.

For timing, use serial local inference including tokenization and a single
forward pass after one warm-up. Exclude loading, protocol checks and
human response time. Report median and maximum ranking time, peak MLX
allocation and peak process RSS. Keep all individual rankings local.

## Host controls

Require Python and Node.js to agree on the initial choices, the exact
additional packet and the result for a confirmed full name or decline.
Require every permitted name to be reachable exactly once, with the
initial positions unchanged. Reject a name outside the original view
before expansion. Never open hidden approvals.

For one partial question per desk, withdraw an omitted report, restore
it with a new grant generation and then add a correction about it. For
each change require refusal of both an obsolete expansion and a decline
on obsolete packets. Keep the request ID fixed. A stale decline tests
the bytes independently of whether a selected name remains available.

Keep automatic selection disabled. Retain the full list as the default
if any path loses a target, accepts a stale choice or introduces a new
wrong selection for any model. No result establishes human usability.
