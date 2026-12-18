"""Read one historical destination from a trusted, already verified review."""

from .model import WireError
from .review_report import present_review


def review_destination(row: dict, field: str) -> dict:
    """Select one changed field without exposing its source or another change.

    Supply fresh get_review_cause structuredContent. The caller authenticates the
    source, selects the note and enforces access. This is never a live check.
    """
    if type(field) is not str or field not in ("status", "receipt_current"):
        raise WireError("expected status or receipt_current")
    # Validate the complete review, including any field that will be omitted.
    report = present_review(row)
    cause = row["cause"]
    if not cause or cause["kind"] != "change" or field not in cause["fields"]:
        raise WireError("no change for the selected field")
    return dict(
        id=report["id"],
        field=field,
        revision=cause["revision"],
        after=cause["fields"][field][1],
        now="unverified",
    )
