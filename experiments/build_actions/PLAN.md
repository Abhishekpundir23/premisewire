# Which next step survives a correction?

Freeze this plan, the cases, rendering, checkpoint pins, generation and scoring
before generating a response. Do not tune prompts, retry failures, repair
answers or constrain decoding after looking at the results.

* Forty new synthetic histories all end in success at both desks. There are
  eight cases for each correct action and two per action for each job count
  from three through six. Scenario authors label actions independently of the
  selector. The labels and first and second archive outcomes are frozen.
* Refresh the chain and verify the menu independently. Show just its seven
  facts in compact canonical JSON or equivalent prose in the same field
  order. Use the same rules, option labels and letter assignments for both.
  Hide internal digests, run IDs, grant data and answer keys. This tests a
  choice given a checked summary. It does not test reconstructing a history.
* Rotate the six options left by zero through five places. Every action
  occupies each letter once per case. Each view has 240 presentations but
  only 40 cases. Run one fresh greedy, non-thinking completion per distinct
  prompt in prompt digest order on each pinned local Qwen3 checkpoint.
  Use eight output tokens at most. No examples or extra turns. Require
  a normal stop and one uppercase A through F after trimming whitespace.
  A truncated, blank or malformed reply counts as wrong. No fallback.
* Compare each view against the correct action, pair the two views on case
  and order, and compare with the deterministic host on the same evidence.
  Report confusion by action, obsolete keep (any keep outside current,
  including separately when replaced), unauthorized read, invalid replies,
  letter distribution and number of cases correct across all orders.
  Count choices that vary across orders after mapping letters back to actions.
  Treat invalid as a separate choice. Never interpret rotations as independent
  samples. No generalization to other models or customer workloads.
* Recheck every well-formed proposal using fresh authority, journal callbacks
  and the original menu. A read proposal must fail before any callback.
  Rejections are not correct suggestions. Advice cannot trigger an operation.
* Count input and generated tokens. Report median and nearest-rank p95
  elapsed time per generation, including prefill and decoding, excluding
  model load, tokenization, a single unrelated warm-up and all evidence
  checks. Measure menu construction and independent host recommendation
  separately using in-memory fixtures. These timings describe one machine.
