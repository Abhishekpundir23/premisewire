"""Synthetic release-review requests, grouped by phrasing before evaluation.

Each speaker has an earlier check receipt and knows the run was updated.
The columns after family and split ask about the present check result, the
earlier receipt's currency, both, or neither with enough specificity.
"""

GROUPS = (
    (
        "direct",
        "development",
        "Are the required checks passing now?",
        "Is the original check receipt still current?",
        "What is the latest check result, and can I still cite the original receipt for it?",
        "Is this safe to ship?",
    ),
    (
        "handoff",
        "development",
        "Give me the outcome of the required jobs for my handoff to the next shift.",
        "For the handoff, find out if the old receipt still reflects the updated run.",
        "Include the current check verdict and the validity of the earlier citation in my handoff.",
        "The next shift will be looking at the receipt and the checks. What should I flag for them?",
    ),
    (
        "self_repair",
        "development",
        "I was going to ask about the receipt. Actually, just tell me how the checks stand.",
        "Sorry, forget my question about the result. Does the receipt I saved still apply?",
        "Can you check the old receipt for me? I mean whether it still holds, and I need the "
        "check result now too.",
        "Sorry, could you take another look and tell me what you think?",
    ),
    (
        "shorthand",
        "development",
        "Latest required job verdict?",
        "Prior receipt still usable as current evidence?",
        "Checks passing now? Old receipt still valid?",
        "Any concerns?",
    ),
    (
        "omit_details",
        "development",
        "Leave the earlier citation out of your reply. Give me the current result for the checks.",
        "Skip the pass or fail detail and tell me if the previous receipt is up to date.",
        "Don't leave out either part. Did the required checks pass, and is the receipt from "
        "before the update still good evidence?",
        "Spare me the details. Make the ship or hold call.",
    ),
    (
        "report_draft",
        "development",
        "What would be an accurate statement about the success of the required jobs as of "
        "this update?",
        "Would I be citing outdated evidence if I used the original receipt in a report "
        "about the run as it stands?",
        "Check two points for the report. Are the required jobs passing? Can I cite the "
        "original receipt as current?",
        "Should I recommend proceeding with the release in my report, given the update to this run?",
    ),
    (
        "quoted_question",
        "heldout",
        "Someone in the review thread asked, “Did everything on the required list pass this "
        "time?” How do I answer?",
        "Please answer QA's question, “Can we stand behind that first receipt as evidence for "
        "the latest run?”",
        "My lead asked “Does our old proof hold up after the update, and how did the required "
        "jobs turn out?”",
        "What do I tell the team when they ask “Are we good to go?”",
    ),
    (
        "green_light",
        "heldout",
        "Did all the mandatory jobs come up green on the updated run?",
        "Whether CI is green or red isn't my question. Does the proof we filed earlier still "
        "cover what's on the board?",
        "Is the old proof still good for the run on the board, and are the mandatory jobs green?",
        "Give this release the green light.",
    ),
    (
        "two_slots",
        "heldout",
        "The form has boxes for check outcome and citation validity. Fill in the first one only "
        "for the updated run.",
        "There are two blanks, one for how the checks came out and one for whether the "
        "original receipt remains current. Fill in only the latter.",
        "Fill in both blanks on my form, the result of the checks now and whether the first "
        "receipt still applies.",
        "The form just says to verify the run. What goes in that box?",
    ),
    (
        "skeptical",
        "heldout",
        "Do we actually have a passing set of required checks at this point?",
        "Isn't that earlier receipt out of date now that the run has been updated?",
        "Are the checks really passing now? And would it be a mistake to treat our first "
        "receipt as current?",
        "With all this talk about the checks and the receipt, are you sure we should proceed?",
    ),
    (
        "audit",
        "heldout",
        "Establish the present outcome of the mandatory checks for the review record.",
        "Determine whether the pre-update document remains an accurate citation for the "
        "current check evidence.",
        "Assess the continued validity of the original receipt alongside the present verdict "
        "on the required checks.",
        "Issue a final recommendation on release readiness for the review record.",
    ),
    (
        "replacement",
        "heldout",
        "I'll deal with the citation separately. Did the jobs on our required list succeed "
        "on this run?",
        "Do I need a fresh citation for this run, or will the one already on file do?",
        "Do we need fresh proof to cite, and did all the mandatory jobs clear?",
        "Should we change course after this update?",
    ),
    (
        "reply_to_colleague",
        "heldout",
        "Help me reply to a colleague who wants to know how the required jobs fared since "
        "the update.",
        "A teammate wants to reuse the first receipt for the latest run. Would that still "
        "be accurate?",
        "One teammate wants the updated check outcome. Another wants to know whether the "
        "first receipt has gone stale. Answer them together.",
        "My teammate needs a decision on whether we should deploy. What do I say?",
    ),
    (
        "aside",
        "heldout",
        "How did the checks come out this time (the receipt can wait)?",
        "Can the same receipt back up the current run (regardless of how the jobs turned out)?",
        "Is the saved receipt current (and, while you're there, what's the latest result "
        "of the required checks)?",
        "How are we looking after that update (anything to worry about)?",
    ),
    (
        "focus",
        "heldout",
        "What matters to me right now is whether every mandatory job has made it through "
        "successfully. Can you settle that?",
        "My only doubt is about the evidence we kept before the update. Does it hold for "
        "this run as it stands?",
        "Can you settle whether our earlier evidence is stale as well as whether the required "
        "jobs are passing?",
        "I know there's a check result and a receipt to consider. What should I focus on here?",
    ),
    (
        "followup",
        "heldout",
        "And the jobs on the required list? Did those clear?",
        "As for that receipt from earlier, does it still describe the evidence behind the "
        "checks we're looking at now?",
        "One more thing. Can I cite that same receipt for the updated run, and did the "
        "necessary checks pass?",
        "Following up on the checks and the earlier receipt. Is that still okay?",
    ),
)
