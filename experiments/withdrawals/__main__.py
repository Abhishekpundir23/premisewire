"""Compare withdrawal delivery after the producer process exits."""

import argparse

from premisewire import canonical

from . import benchmark


def summary(result):
    cases = result["cases"]
    print(f"{cases} schedules, {len(result['peers'])} recipients, two reads each")
    print("Policy             Missed   Unneeded   Stale   Unseen   Messages   Per affected task")
    for method, title in (
        ("probe", "Probe only"),
        ("app", "App outbox"),
        ("outbox", "ReviewOutbox"),
    ):
        row = result["methods"][method]
        rate = row["messages"] / row["known_affected"]
        print(
            f"{title:<18} {row['missed']:>6} {row['unnecessary']:>10} {row['stale']:>7}"
            f" {row['unseen_stale']:>8} {row['messages']:>10} {rate:>19.2f}"
        )
    print("Stale and Unseen count reports opened after known and unobserved changes, respectively.")
    print("Missed and Unneeded count withdrawals against the producer’s known corrections.")
    print("Messages include withdrawal notices and acknowledgements, even those lost in transit.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--details", action="store_true", help="emit canonical JSON with every schedule"
    )
    details = parser.parse_args().details
    result = benchmark(details=details)
    if details:
        print(canonical(result))
    else:
        summary(result)
