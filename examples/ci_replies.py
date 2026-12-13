"""Replay two simulated QA replies against three trusted capture-github JSON files."""

import argparse
from hashlib import sha256
from pathlib import Path

from premisewire import WireError, canonical, capture_network, issue_reply, verify_reply
from premisewire.github import compare_runs, from_capture
from premisewire.protocol import MAX_PACKET, decode

_SAMPLE = Path(__file__).parent / "network" / "before.pwn"


def network_source(record: dict) -> str:
    """Use only the selected CI observations for Build. All consumers are simulated."""
    checks = from_capture(record)
    scope = [record[k] for k in ("repository", "workflow_id", "run_id", "attempt")]
    name = "ci." + sha256(canonical(scope).encode()).hexdigest()[:20]
    sample = _SAMPLE.read_text(encoding="utf-8")
    _, marker, consumers = sample.partition("\nnode qa ")
    if not marker:
        raise WireError("missing simulated QA node")
    return (
        f"network 1 {name}\nnode build checks.pass\n{checks}"
        f"\n# All downstream agents are simulated.{marker}{consumers}"
    )


def _changes(old, new):
    delta = compare_runs(old, new)
    if delta["kind"] == "rerun":
        raise WireError("all three captures must come from one attempt")
    # A job can progress or finish without supplying positive or negative evidence.
    return {
        "kind": delta["kind"],
        "changed_jobs": delta["revisit"],
        "new_evidence": delta["explanation"]["changed"],
        "unresolved": delta["unresolved"],
        "blockers": delta["blockers"],
    }


def report(before: dict, reviewed: dict, latest: dict) -> dict:
    """Issue in chronological order and deliver the newer reply first."""
    first = _changes(before, reviewed)
    last = _changes(reviewed, latest)
    baseline, middle, tip = map(network_source, (before, reviewed, latest))
    pin = capture_network(tip)["fingerprint"]
    reviews = {"qa-early": middle, "qa-later": tip}
    replies = {
        key: issue_reply(baseline, source, "qa", request=key) for key, source in reviews.items()
    }
    deliveries = [
        verify_reply(
            canonical(replies[key]).encode(),
            "qa",
            request=key,
            before=baseline,
            reviewed=reviews[key],
            latest=tip,
            expected_latest=pin,
        )
        for key in reversed(reviews)
    ]
    return {
        "run": {k: latest[k] for k in ("repository", "workflow_id", "run_id", "sha", "attempt")},
        "captures": {
            "before": before["fingerprint"],
            "reviewed": reviewed["fingerprint"],
            "latest": latest["fingerprint"],
        },
        "simulated_nodes": ["qa", "release", "coordinator", "docs", "support"],
        "build": {
            "before": before["status"],
            "reviewed": reviewed["status"],
            "latest": latest["status"],
        },
        "before_to_reviewed": first,
        "reviewed_to_latest": last,
        "deliveries": deliveries,
    }


def _read(path):
    with path.open("rb") as stream:
        return decode(stream.read(MAX_PACKET + 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("before", "reviewed", "latest"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        result = report(_read(args.before), _read(args.reviewed), _read(args.latest))
    except (OSError, WireError) as exc:
        parser.error(str(exc))
    print(canonical(result))


if __name__ == "__main__":
    main()
