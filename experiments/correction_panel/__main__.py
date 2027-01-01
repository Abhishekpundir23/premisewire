"""Replay authorized sections in Node.js or measure one isolated Python pass."""

import argparse

from premisewire import canonical

from .study import check, measure

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--measure", type=int, choices=range(3))
    args = parser.parse_args()
    print(canonical(check() if args.measure is None else measure(args.measure)))
