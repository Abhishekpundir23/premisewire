"""Opt-in delivery for hosts expecting many retries of already committed choices."""

from .correction_choices import verify_correction_choice
from .correction_expansion import expand_correction_choices, verify_expanded_choice
from .correction_queue import CorrectionQueue, _lookup
from .correction_submission import read_correction_submission
from .correction_target import _Latest
from .journal import Journal
from .model import WireError
from .protocol import canonical


def submit_read_first(
    queue: CorrectionQueue,
    submission_bytes: bytes,
    journal: Journal,
    request: str,
    selection: str | None,
    *,
    conversation: str,
    stage: str,
    writer: str,
    latest: _Latest,
) -> dict:
    """Acknowledge a verified committed retry, otherwise use the ordinary writer path.

    A miss costs another transaction. The host supplies the original authenticated
    action and live permission on every call, including retries.
    """
    route = dict(conversation=conversation, stage=stage)
    reply = read_correction_submission(submission_bytes, **route)
    if selection is not None and type(selection) is not str:
        raise WireError("expected the original correction choice")
    opts = dict(writer=writer, latest=latest)
    with queue._transaction() as db:
        db.execute("PRAGMA query_only=ON")
        row = _lookup(db, conversation)
        menu, more, display = row["menu"], row["more"], row["display"]
        if stage == "short" and selection == "all":
            if more is not None:
                current = expand_correction_choices(menu, reply, journal, request, **opts)
                if (
                    row["view"] != "short"
                    or more != reply
                    or display != canonical(current).encode()
                ):
                    raise WireError("different correction expansion")
                # Even after a final answer, Show all can only acknowledge its own step.
                return dict(**route, outcome="duplicate", sequence=None)
        elif row["sequence"] is not None:
            active = "expanded" if more is not None else row["view"]
            if stage != active or row["stage"] != stage or row["selection"] != selection:
                raise WireError("different choice already recorded")
            if stage == "expanded":
                verify_expanded_choice(
                    reply, display, menu, more, journal, request, selection, **opts
                )
            else:
                verify_correction_choice(
                    reply, menu, journal, request, selection, view=stage, **opts
                )
            return dict(**route, outcome="duplicate", sequence=row["sequence"])

    # Never upgrade a snapshot or reuse its contents. A competing writer may
    # have advanced the conversation or the grant may have changed meanwhile.
    return queue.submit(submission_bytes, journal, request, selection, **route, **opts)
