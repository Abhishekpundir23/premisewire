"""Accept and refresh a local two-answer review without printing either archive path."""

import sys

from .build_explanation import MAX_BUILD_EXPLANATION
from .build_reopen import MAX_BUILD_REOPEN
from .build_reopen_journals import (
    bookmark_build_followup_journals,
    refresh_build_followup_journals,
)
from .build_review_cli import _input, _json
from .protocol import canonical

_MESSAGES = {
    "current": "Both records still support the saved answer.",
    "replaced": "A newer second record replaces the saved answer.",
    "replan": "The first record changed. The old plan no longer applies.",
    "recaptured": "The capture history changed. Start a new comparison.",
    "withdrawn": "Permission was withdrawn. Neither journal was opened.",
    "changed": "Permission changed during the check. Retry with current approvals.",
    "unavailable": "A current journal or publication record could not be verified.",
}


def _text(result):
    lines = [_MESSAGES[result["status"]]]
    if result["current"] is not None:
        answer = result["current"]
        if answer["answer"] is None:
            lines.append("The second record has a gap.")
        state = answer["updated"]["evidence"]
        label = "the same" if state == "same" else state
        lines.append(f"With both records checked, the save histories are {label}.")
    elif result["first"] is not None:
        first = result["first"]
        lines.append("The second journal was not opened.")
        if first["answer"] is None:
            lines.append("The first record has a gap. Obtain the missing evidence.")
        elif first["updated"]["evidence"] == "uncertain":
            lines.append("Plan a new comparison before requesting a second lookup.")
        else:
            lines.append("The first answer alone settles the comparison. Review it separately.")
    else:
        lines.append("No current finding is available.")
    lines.append("The saved review is unchanged. This check does not authorize a release.")
    return "\n".join(lines) + "\n"


def reopen(args, read, left, right, expected):
    def packet(path, label):
        return _input(read, path, MAX_BUILD_REOPEN, label)

    def authority():
        return _json(packet(args.authority, "follow-up authority"), "follow-up authority")

    inputs = (
        args.journal,
        args.next_journal,
        packet(args.answer, "second reply"),
        packet(args.plan, "follow-up plan"),
        packet(args.previous, "first answer"),
        _input(read, args.explanation, MAX_BUILD_EXPLANATION, "explanation packet"),
        left,
        right,
    )
    if args.action == "bookmark-build-followup":
        result = bookmark_build_followup_journals(*inputs, expected=expected, authority=authority)
        output = canonical(result)
    else:
        saved = _json(packet(args.bookmark, "follow-up bookmark"), "follow-up bookmark")
        check = None if args.verify is None else packet(args.verify, "follow-up refresh")
        result = refresh_build_followup_journals(
            *inputs, expected=expected, bookmark=saved, authority=authority, verify=check
        )
        output = canonical(result) if args.text is None else _text(result)
    sys.stdout.buffer.write(output.encode())
    return 0
