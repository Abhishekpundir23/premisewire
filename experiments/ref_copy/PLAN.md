# Can a drafting model place a reference?

## Decision before inference

A full reference requires copying 46 characters. Test whether a single letter, expanded by a trusted host from the original menu, improves correct delivery when candidate order changes. Use Qwen3 1.7B as the primary checkpoint. For each of twelve held-out requests (two fields in each of six desks), count success only if both menu orders produce the correct result. Report paired wins, ties and losses. Continue testing local aliases only if they win more requests than full references and no wrong cell is released. This is a development decision. Any wrong release breaks the host contract.

Also show 0.6B, checked literal copying, exact answers in each field, wrong menu choices, invalid output, truncations and input and generated token counts. Compare to a fixed host template. No threshold certifies readiness for customer use. A host that already knows the desired field can fill it without a model.

## Fixed design

Commit the plan, corpus, study, runner, receiver, tests and scorer before generation. Run on a clean export and verify byte-identical fingerprints on Python 3.11–3.14. Use the two [pinned local MLX 4-bit checkpoints](../transfer/study.py), 0.6B first. Verify local asset hashes and the [pinned software](../scope/study.py) on Python 3.12. Use greedy generation with the non-thinking chat frame in `study.py` and one unrelated warm-up. Sort by SHA-256 of exact prompt text. Use separate prompts, at most 384 input tokens and 64 generated tokens, without retries, shared dialogue or tuning. Keep unedited outputs local and record archive hashes.

Two development desks and six held-out desks each contain one note. The held-out desks span every directed edge among three status labels. Each note's first change also expires its original receipt. A later attempt restores the earlier status. The eight disposable databases use deterministic fixture tickets for byte replay. Compare against a calculation from the required jobs. Never use fixture tickets for a real desk.

Request each field in both menu orders under all three presentations. Every task has the same instruction and two labeled one-element JSON arrays. The requested field is explicit. This isolates selecting and copying. There are 96 prompts per model. The host independently fixes the expected field and never uses a reply to choose the underlying lookup.

- **Literal** shows the two factual values. Compare the returned array to the freshly computed scalar array. A value alone has no source binding.
- **Reference** shows opaque references. Pass the raw reply to the production resolver.
- **Alias** labels the first entry `["a"]` and the second `["b"]`. The trusted host keeps the exact menu, maps the response to the original reference, then calls the same resolver. The letter is meaningful only in this one exchange. No authority or persistent identity travels in it.

The only allowed variation is one trailing LF. A reply equal to the other entry is a wrong choice. All other deviations are invalid. Reject both at delivery. Abort scoring if an accepted value disagrees with job evidence or a correct response fails on a fresh queue. Model replies never confirm a display. Count tokens as reported by the runner, including any terminal token. Each field reuses the same note and both orders are related. Receipt expiry always yields false, so constant answers can score well. No customer data, live approvals or price estimates are involved.
