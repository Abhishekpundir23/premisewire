"""Recover a maintenance ticket after one worker's reply is lost.

Run python -m examples.journal_session_demo. Add --json to inspect the three
synthetic PWJ1 frames, receipt and report. A real host must authenticate the
policy, receiver and pins separately from the frames.
"""

import argparse
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import Journal, JournalStore, Watch, canonical, parse

SOURCE = """wire 1 maintenance
source bench passed
source tablet fault
rule finish close <- passed
rule hold !close <- fault
bench:1 + passed "Printer P4 passed the alignment test."
tablet:1 + fault "A technician reported a jam on P4."
tablet:2 - tablet:1 "The jam was on P7. The technician corrected the ticket."
"""
TICKET = "wo-214"


def run():
    policy, events = parse(SOURCE)
    groups = [dict(kind="commit", events=[e.id]) for e in events]
    # Local fixtures stand in for independently trusted publication pins.
    opening, fault, fixed = (
        Journal(policy, TICKET, events[:n], boundaries=groups[:n]) for n in (1, 2, 3)
    )
    first = opening.update()
    alert = fault.update(opening.pin)
    correction = fixed.update(fault.pin)

    with TemporaryDirectory() as root:
        path = Path(root) / "maintenance.sqlite"
        desk = JournalStore(path, policy, TICKET)
        desk.apply(first, target=opening.pin)
        # Two connections overlap. Both workers have seen the passing test.
        with desk.session(target=opening.pin) as intake, desk.session(target=opening.pin) as backup:
            original = Watch(backup.journal, ["close"])
            saved = intake.apply(alert, target=fault.pin)
            # Simulate losing intake's reply. Route the identical request to backup.
            confirmed = backup.apply(alert, target=fault.pin)
            extra = len(confirmed.boundaries) - len(saved.boundaries)
            held, alert_report = original.follow(confirmed, target=fault.pin)
            latest = backup.apply(correction, target=fixed.pin)
            live, fix_report = held.follow(latest, target=fixed.pin)

        # The consumer last acknowledged the opening. Recover both saves from disk.
        stored = JournalStore(path, policy, TICKET, read_only=True).read()
        recovered, report = Watch.replay(stored, ["close"], since=opening.pin, target=fixed.pin)

    receipt = recovered.receipt("close")
    if extra or report["steps"] != alert_report["steps"] + fix_report["steps"]:
        raise RuntimeError("recovered history differs from the two live updates")
    if receipt != live.receipt("close") or receipt != original.receipt("close"):
        raise RuntimeError("expected the original evidence after the correction")
    return dict(
        receiver=TICKET,
        policy=asdict(policy),
        frames=[first.hex(), alert.hex(), correction.hex()],
        fault_pin=fault.pin,
        extra_saves_on_retry=extra,
        receipt=receipt,
        report=report,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the machine-readable exchange")
    args = parser.parse_args(argv)
    result = run()
    if args.json:
        print(canonical(result))
        return
    report = result["report"]
    answer = report["answers"]["close"]
    alert, fix = (step["changes"]["close"]["status"] for step in report["steps"])
    print(f"{TICKET.upper()}  |  Printer P4  |  Can we close this ticket?")
    print(f"Opening    {answer['before']:<10}  The alignment test passed.")
    print(f"Intake     {alert:<10}  Jam reported. The save succeeded but the reply was lost.")
    print(f"Backup     {alert:<10}  Retrying added {result['extra_saves_on_retry']} saves.")
    print(f"Backup     {fix:<10}  The jam was on P7. The technician corrected the ticket.")
    print(
        f"Reopened   {len(report['steps'])} updates recovered. The original receipt still matches."
    )
    if answer["findings"]["conflict"] == "yes":
        print("Review     The ticket was on hold between saves.")


if __name__ == "__main__":
    main()
