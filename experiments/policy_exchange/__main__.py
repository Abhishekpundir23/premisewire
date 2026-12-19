"""Offline comparison of review decisions in two processes."""

import argparse

from premisewire import canonical

from . import study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include every synthetic handoff")
    args = parser.parse_args()
    result = study()
    if not args.details:
        result.pop("rows")
        result.pop("rules")
    print(canonical(result))
