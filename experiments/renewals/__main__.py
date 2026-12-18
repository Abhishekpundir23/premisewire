"""Compare evidence transfers and the resulting review decisions."""

import argparse

from premisewire import canonical

from . import benchmark


def summary(result):
    print(f"{result['cases']} updates, two independent desks")
    print("Approach   Requests   Bytes   Control   Repeated rows   Renewed   Held   Stale")
    for method, m in result["methods"].items():
        print(
            f"{method:<10}{m['requests']:>9}{m['bytes']:>8}{m['control_bytes']:>10}"
            f"{m['repeated_rows']:>16}{m['renewed']:>10}{m['held']:>7}{m['stale']:>8}"
        )
    print("Stale means use of a cached copy after the authority advanced.")
    if "zlib" in result:
        print(f"Evidence bytes compressed separately with zlib {result['zlib']} at level 6")
        for method, m in result["methods"].items():
            print(f"{method:<10}{m['zlib_bytes']:>9}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="emit canonical JSON")
    parser.add_argument("--compressed", action="store_true", help="also measure zlib payloads")
    args = parser.parse_args()
    result = benchmark(details=args.details, compressed=args.compressed)
    if args.details:
        print(canonical(result))
    else:
        summary(result)
