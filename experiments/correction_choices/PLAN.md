# Does a two-choice question reduce reading?

26 December 2026. Internal prospective comparison. Record a local fingerprint of this plan, corpus, ranking and evaluation code before computing any results. Publish the materials together after testing. Retain negative results. All claims and interactions are synthetic. No model inference, user data or writes to a journal.

## Decisions before scoring

Use 48 new English conversations authored separately from the ranker. Each has six active claims by the requester, at least one withdrawal by that writer and at least one other writer's claim. Cover similar names, repeated events, corrected claims and indirect references. Each family has nine clear requests and three ambiguous ones. Balance the 36 intended IDs equally over the six eligible positions. Do not provide labels to the readers.

Compare the complete chronological list against two ranked choices with **Show all** and **None of these**. The complete list always offers **None of these**. For each eligible claim collect distinct runs of ASCII letters and digits from the literal and evidence. Lowercase after extraction. Use the same tokenization for the request. Remove the fixed [stop words](../../src/premisewire/correction_choices.py). Each shared term contributes seven minus the number of eligible claims containing it. Break ties by most recent assertion first. For a diagnostic also count targets in the two most recent eligible claims, without using the request.

Advance the short view for further study if it includes at least **27 of 36** intended IDs on first display, reduces **total displayed words by at least 25%** over the 48 conversations, retains every intended ID after expansion, and accepts **zero** hidden IDs, substituted replies or stale replies. The units are conversations. This is an engineering screen with no statistical or human usability claim.

## Simulated use

Assume the writer recognizes the intended assertion whenever present. On the full menu they choose it or select None on an ambiguous request. On the short menu they choose the intended ID if visible. Otherwise they ask to see the complete list, including on **every ambiguous request**, and then use the full-menu rule. This conservative assumption charges the cost of rereading both suggestions on expansion. Each displayed menu counts as one question, so expansion costs one follow-up. For each choice count whitespace-separated words in `ID literal evidence`. Count the action labels as displayed. Exclude the shared request, headings and controls outside the menu. Report both totals and each family's outcomes. Also report the word cost if ambiguous writers choose None on the first screen.

Report separately how often an uncritical **first-row** selection on each initial menu is accepted but wrong, including any pick on an ambiguous request. This stress case tests how easily a writer can make an eligible mistake. It measures no actual click rate. Report every wrong first pick even if the engineering screen passes. The reader cannot infer intent.

## Interoperability and freshness

Exchange both menus and every legal selection between Python and Node.js. Verify byte identity and independent replay. Submit every active but hidden ID, one foreign assertion, one withdrawn assertion and a request to expand an already complete menu. Verify each legitimate reply again with a substituted selection. Require the host to retain the original displayed menu, authenticated selection, request, view and writer independently.

For each legal reply, repeat both answering and verifying after revocation, renewal and a correction. For the correction withdraw the oldest eligible assertion and append a replacement of opposite polarity. Use the updated journal and its own current display grant. Count how many old ID selections still refer to active assertions. Even these must fail against the old menu. Report refusals separately per reader and operation. Reject any disagreement. The journal changes are synthetic inputs supplied by the harness. Neither reader can make those changes.
