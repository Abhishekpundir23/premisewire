"""Independent replay of prevalidated, append-only temporal fixtures."""

from ..receiver.reader import replay as compare


def replay(case: dict) -> dict:
    """Compare the accepted decision with now without using the authored answers.

    The conventional reader visits every relevant path and compares active
    observation IDs. This assumes the host already checked immutable prefixes.
    """
    latest = case["latest"]
    accepted = case["accepted"]
    pair = compare(
        accepted, accepted if latest is None else latest, case["node"], list(case["unavailable"])
    )
    then = pair["before"]
    now = None if latest is None else pair["after"]
    same = None if now is None else pair["current"]
    if now is None:
        current = "wait"
    elif now != "supported":
        current = "reject"
    elif same:
        current = "rely"
    else:
        current = "refresh"
    return dict(
        then_status=then,
        now_status=now,
        same_evidence=same,
        historical="rely" if then == "supported" else "reject",
        current=current,
    )
