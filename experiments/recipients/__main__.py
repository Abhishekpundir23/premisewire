"""Compare independent Python and Node.js recipients using the same Python offers."""

import argparse

from premisewire import canonical

from . import benchmark


def summary(result):
    print(f"{result['cases']} schedules per recipient and encoding, two reads per schedule")
    print("Wire  Recipient  Arrivals   Released   Stale   Withdrawals   Rejected replies")
    for encoding in ("json", "a2a"):
        for key, label in (("python", "Python"), ("node", "Node.js")):
            row = result["methods"][encoding][key]
            print(
                f"{encoding:<5} {label:<9} {row['arrivals']:>8} {row['returned']:>10}"
                f" {row['stale']:>7} {row['withdrawn']:>13} {row['rejected']:>18}"
            )
    print("Stale reports are included in Released. Each withdrawal counts its intended route.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="emit canonical JSON for all trials")
    details = parser.parse_args().details
    result = benchmark(details=details)
    if details:
        print(canonical(result))
    else:
        summary(result)
