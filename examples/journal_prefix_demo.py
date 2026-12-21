"""Check two competing corrections to a bookstore pickup.

Run python -m examples.journal_prefix_demo. Add --json for the checked reports
and synthetic frames. A host must authenticate the policy, receiver and pins
independently of the supplier and retain the original local snapshot for retries.
"""

import argparse
from dataclasses import replace

from premisewire import Journal, Watch, WireError, canonical, parse

SOURCE = """wire 1 bookstore
source shop paid
source desk shelved collected
rule ready pickup <- paid & shelved
rule taken !pickup <- collected
shop:1 + paid "Order 817 was paid online."
desk:1 + shelved "Order 817 is on shelf B4."
desk:2 + collected "The scanner lists 817 as collected."
desk:3 - desk:2 "The pickup receipt belongs to order 871."
"""
# A fixture stands in for the order service's independent approval.
TARGET = "24b73250fc2bad7f3b2a3ce3433c2560e7c9edd9c2c878d2ddc2ec9c4e03a371"


def _refused(saved, local, frame, suffix):
    try:
        saved.apply_partial(frame, local=local, suffix=suffix, target=TARGET)
    except WireError:
        return True
    raise RuntimeError("expected the bookstore to refuse this delivery")


def run():
    policy, events = parse(SOURCE)
    cuts = [dict(kind="commit", events=[e.id]) for e in events]
    opening = Journal(policy, "order-817", events[:2], boundaries=cuts[:2])
    # The counter has the pickup scan but hasn't received the correction.
    local = Journal(policy, "counter", events[1:3], boundaries=cuts[1:3])
    request = opening.inventory(local)
    watch = Watch(opening, ["pickup"])

    approved = Journal(policy, opening.receiver, events, boundaries=cuts)
    frame, suffix = approved.supply(opening, request)
    saved = opening.apply_partial(frame, local=local, suffix=suffix, target=TARGET)
    if saved.update() != approved.update():
        raise RuntimeError("pickup history differs from the approved order")

    # A competing withdrawal cancels the shelf record instead of the receipt.
    other = replace(events[-1], value="desk:1", evidence="The B4 shelf label belongs to order 871.")
    alternate = Journal(policy, opening.receiver, (*events[:-1], other), boundaries=cuts)
    same_frame, competing = alternate.supply(opening, request)
    if frame != same_frame:
        raise RuntimeError("expected the same publication order")
    _refused(opening, local, frame, competing)
    _refused(saved, local, frame, competing)

    # The reply was lost. A newer counter snapshot would imply a different packet.
    advanced = Journal(policy, local.receiver, events[1:], boundaries=cuts[1:])
    rejected = _refused(saved, advanced, frame, suffix)
    retry = saved.apply_partial(frame, local=local, suffix=suffix, target=TARGET)
    if retry is not saved:
        raise RuntimeError("retry changed the order history")

    def case(journal, packet):
        # The shelf report is a counterfactual evaluated under its own pin.
        _, report = watch.follow(journal, target=journal.pin)
        correction = journal.events[-1]
        return dict(
            withdrawal=correction.value,
            evidence=correction.evidence,
            suffix=packet.hex(),
            pin=journal.pin,
            report=report,
            accepted=journal.pin == TARGET,
        )

    return dict(
        order="817",
        source=SOURCE,
        receiver=opening.receiver,
        opening=opening.update().hex(),
        since=opening.pin,
        local_receiver=local.receiver,
        local=local.update().hex(),
        local_pin=local.pin,
        inventory=request.decode(),
        frame=frame.hex(),
        target=TARGET,
        cases=dict(receipt=case(saved, suffix), shelf=case(alternate, competing)),
        retry=dict(
            advanced=advanced.update().hex(),
            advanced_pin=advanced.pin,
            advanced_rejected=rejected,
            extra_saves=len(retry.boundaries) - len(saved.boundaries),
        ),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print both histories and the retry")
    args = parser.parse_args(argv)
    data = run()
    if args.json:
        print(canonical(data))
        return
    receipt = data["cases"]["receipt"]
    report = receipt["report"]
    answer = report["answers"]["pickup"]
    hold = report["steps"][0]["changes"]["pickup"]["status"]
    print("Bookstore  |  Order 817  |  Can the customer collect the books?")
    print(f"Opening     {answer['before']:<10}  Paid and on shelf B4.")
    print(f"Counter     {hold:<10}  A receipt says the order was collected.")
    print(f"Approved    {answer['after']:<10}  {receipt['evidence']}")
    print("Rejected    Withdrawing the shelf scan would block pickup.")
    print("Lost reply  The newer counter snapshot was refused.")
    print(f"Retry       The original copy added {data['retry']['extra_saves']} saves.")


if __name__ == "__main__":
    main()
