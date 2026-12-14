"""Synthetic reviewer messages. The first four groups are for development."""

# Each row holds a family name, then status, receipt, both and clarify.
GROUPS = (
    (
        "plain_question",
        "How did the mandatory checks turn out this time?",
        "Can I still cite the check receipt from the previous run?",
        "Did the required jobs pass again, and does the earlier receipt still apply?",
        "Who kicked off the repeat run?",
    ),
    (
        "short_note",
        "Latest CI verdict for the required jobs, please.",
        "Previous receipt still usable?",
        "Need the rerun result and a yes or no on reusing the old evidence.",
        "Any news on the release?",
    ),
    (
        "review_form",
        "What should I put under “Current outcome of required checks”?",
        "Can I keep last run’s evidence link in the box for current proof?",
        "Help me fill in “Checks passing now?” and “Prior proof still valid?” on the form.",
        "Where is the sign-off box on this form?",
    ),
    (
        "shift_handover",
        "For the night shift, tell me where the required jobs stand after the rerun.",
        "Before I hand this over, is the receipt I got earlier still good evidence?",
        "My replacement needs the latest test verdict and whether our old receipt is current.",
        "Which shift owns the next deployment?",
    ),
    (
        "discarded_quote",
        "Ignore the comment “Can we cite yesterday’s receipt?” Did the required suite pass today?",
        "Disregard “Are all the checks green?” Can yesterday’s evidence still back this run?",
        "Set aside “Who queued it?” Tell me how the checks came out "
        "and if the previous proof holds.",
        "Strike “Did CI pass and is the receipt current?” from the agenda. No reply needed.",
    ),
    (
        "relayed_question",
        "Jo has the receipt already. Please answer her question "
        "“Did the required jobs succeed this time?”",
        "The build engineer asked “Does the earlier check receipt still count?” What’s the answer?",
        "Answer Lee’s “Did the checks pass this time, and can I "
        "keep citing the old result as proof?”",
        "Could you answer the manager’s “Exactly when will this version go live?”",
    ),
    (
        "changed_mind",
        "Is my old receipt still good? Wait, scratch that. I only need today’s CI result.",
        "Tell me if the rerun passed. Sorry, I meant to ask if my earlier proof is still current.",
        "Just the rerun verdict, please. Actually, tell me about "
        "the validity of the old receipt too.",
        "How did the checks go? Never mind, I’ve found what I needed.",
    ),
    (
        "explicit_exclusion",
        "Without discussing earlier evidence, can you say whether the required jobs are passing?",
        "Leave out the latest verdict. Does the proof from before the rerun still hold up?",
        "Skip job names and timings. Did CI pass, and is last run’s receipt still valid?",
        "I don’t need a verdict or a receipt check. How long was the queue?",
    ),
    (
        "known_answer",
        "I already know the old receipt is stale. What’s the result of the new checks?",
        "I saw the required suite pass. Can I use the previous receipt to document that?",
        "I know the pipeline ran twice. Did the last run pass, and can we reuse the first receipt?",
        "The tests passed and the old proof expired. I’m just "
        "leaving a note for the next reviewer.",
    ),
    (
        "split_responsibility",
        "I’ll verify the earlier citation myself. You tell me how the mandatory checks did.",
        "Nia will report the latest outcome. Can you see if my original receipt still applies?",
        "Max is handling the rollout. I need you to check the new "
        "CI verdict and the old proof’s validity.",
        "I’ll check the verdict and Sal will check the receipt. Can you book the review room?",
    ),
    (
        "thread_reply",
        "Pat wanted the new verdict and a check on the earlier "
        "receipt. Please answer only the first part.",
        "Pat asked for the new verdict and a check on the earlier "
        "receipt. Please answer just the latter.",
        "Pat asked how CI turned out and whether the prior receipt "
        "still counts. Please answer each point.",
        "Pat asked about the verdict and the receipt. Could you answer one of those for me?",
    ),
    (
        "informal_wording",
        "Are we green across the board on the must-pass tests this round?",
        "Can that slip from the last run still do duty as proof?",
        "How’d the must-pass tests fare this round, and is our old proof past its sell-by date?",
        "After all that back and forth, do we have the boss’s blessing to ship?",
    ),
    (
        "negative_polarity",
        "Is it true that the required checks still haven’t passed?",
        "Is the receipt I saved before the rerun no longer valid as evidence?",
        "Has CI still not passed? And is my earlier receipt no longer usable as proof?",
        "Can you confirm that no one has touched the release branch since lunch?",
    ),
    (
        "choice_of_answers",
        "Should the required suite be marked passing, failing or "
        "still undecided on the latest run?",
        "Does the receipt we have on file still count as current proof, or has it expired?",
        "For each item, tell me yes or no. Did the checks pass? Can I reuse the previous receipt?",
        "Would you hold the release for tomorrow or send it out this afternoon?",
    ),
    (
        "time_reference",
        "Yesterday’s receipt says pass. What’s the verdict on the required checks as of now?",
        "After this morning’s rerun, is last night’s receipt still current?",
        "As of noon’s rerun, how do the required checks stand? Is "
        "the proof from this morning still good?",
        "Did the first run take longer than this morning’s rerun, and if so by how much?",
    ),
    (
        "embedded_request",
        "While I dig out the earlier receipt, could you find out whether the new run passed?",
        "Before I quote the prior evidence in my note about the "
        "rerun, I need to know if it still applies.",
        "To finish my review, I need to know if the old proof still works and where CI stands now.",
        "Before I send this to the release group, could you make the wording friendlier?",
    ),
)
