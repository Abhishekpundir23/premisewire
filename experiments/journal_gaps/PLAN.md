# When can a missing save stop mattering?

Freeze the following paired histories and scoring rule before seeing any analysis results. Use the [checkout release policy](../journal_comparison/cases.py) throughout. A desk can be missing save boundaries but has all the events covered by its pin. Consider the two desks' hidden choices independently.

## Three separate samples

1. **Prior reviews.** Reuse all 32 synthetic review pairs in their original order. Keep the examples without gaps to test compatibility with the existing comparison.
2. **Small exhaustive matrix.** Both desks first save an approval and passing test together. The runner disputes its pass. Security asserts a hold and withdraws it. Generate every publication of these three events respecting writer order, including ties, then label every resulting group independently as known or missing. There are one, four and three possible publications with one, two and three groups. This gives 42 histories per desk. Cross all 42 × 42 in QA then release order. All close with identical evidence and verdicts.
3. **Controls.** Test two separate gaps containing holds and withdrawals, mixed with monitor traffic or a visible correction. Exercise projection with enough monitor interleavings to exceed 256 raw histories. Exercise the exact limit and overflow with one writer in one or two gaps, both directions, different closing values, and multiple writers. Include an over-limit case where a verdict match would in fact be safe. Report the cost of withholding it.

## Reference and checks

Enumerate *unprojected* histories for every desk, even above the reader limit. For each gap and each possible number of nonempty saves, assign its events to save numbers. Enforce nondecreasing positions for each writer. Keep known commits intact. Combine all gap choices, replay each full history from empty and compute the release application's verdict and complete relevant active assertions after every save. Omit successive repeats separately on each axis. Count projected schedules separately by removing only monitor records and any resulting empty saves from the completed histories.

For an axis, compare every possible left sequence with every possible right sequence. An answer is certain only if all pairs agree on whether the sequences match. Check the counts of distinct left, right and shared sequences. Check the original observation and schedule counts as well. If either desk has more than 256 projected schedules, require the original answer and no sequence counts. Reject any definite claim the unrestricted reference does not support.

Report original uncertainties, how many become definite matches, how many become definite differences, unresolved ambiguities and missed resolutions due to the limit. As a shortcut, pretend every gap was one indivisible save. Count its false matches and false alarms, and count definite answers on ambiguous cases separately. Require Python and Node.js to reproduce and verify every canonical packet byte for byte. Report packet sizes and digests with one LF after each packet for hashing only.

The units are comparisons on a fixed synthetic policy. Pairs share inputs. The number of unnecessary uncertainty flags removed does not measure staff time, customer demand or operational accuracy.

The [input generator](cases.py) lists 32 earlier reviews, 1,764 matrix pairs and 13 controls. The SHA-256 of canonical JSON rows of sample, name, left pin, right pin and goal in generation order is `03b381a634ca3b7636fb7a1facbcf9dc3ead312b9caf1b926f447a835617fe74`.
