"""Review a proposed correction in a synthetic release chat without changing any records."""

import argparse
import sys

from premisewire import (
    Journal,
    WireError,
    canonical,
    check_correction_target,
    parse,
    verify_correction_target,
)

THREAD = """wire 1 build
source qa linux.pass windows.pass
source release ready

qa:1 + linux.pass "Linux passed."
qa:2 + windows.pass "Windows passed."
release:1 + ready "The release is ready."
qa:3 - qa:1 "I read the Linux log from the previous build."
qa:4 + !linux.pass "Linux failed on this build."
"""
WITHDRAWAL = 'qa:5 - qa:4 "The Linux runner was offline."'
REQUEST = "I need to correct my revised Linux result."
# Only the demo knows which result the speaker meant.
INTENDED = "qa:4"
PLATFORMS = {"qa:2": "Windows", "qa:4": "Linux"}


def journal(*, withdrawn=False):
    policy, events = parse(THREAD + (WITHDRAWAL if withdrawn else ""))
    boundaries = [dict(kind="commit", events=[event.id]) for event in events]
    return Journal(policy, "desk", events, boundaries=boundaries)


def review(proposal, scenario):
    current = journal()
    generation = 1

    def latest():
        # This in-memory host stands in for a live lookup on every call.
        return dict(pin=current.pin, writer="qa", generation=generation)

    report = check_correction_target(current, REQUEST, proposal, writer="qa", latest=latest)
    packet = canonical(report).encode()

    if scenario == "renewed":
        generation += 1
    elif scenario == "withdrawn":
        current = journal(withdrawn=True)

    return verify_correction_target(packet, current, REQUEST, proposal, writer="qa", latest=latest)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--proposal", default=INTENDED, help="try qa:4, qa:2 or qa:1")
    choice.add_argument("--clarify", action="store_true", help="ask QA to identify the result")
    parser.add_argument(
        "--scenario", choices=("current", "renewed", "withdrawn"), default="current"
    )
    args = parser.parse_args(argv)
    try:
        report = review(None if args.clarify else args.proposal, args.scenario)
    except WireError:
        print("No verified proposal to display.", file=sys.stderr)
        return 2

    print(f'QA says, "{REQUEST}"')
    target = report["target"]
    if target is None:
        print('Reviewer asks, "Which result do you mean?"')
    else:
        print(f"{target} is an active QA assertion.")
        print(f'Reviewer asks, "Did you mean the {PLATFORMS[target]} result?"')
        if target != INTENDED:
            print("Example mismatch. QA meant Linux.")
    print("No records changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
