"""Run from the project root with PYTHONPATH=src python3 -m experiments.delivery."""

import argparse

from premisewire import canonical

from . import benchmark

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include every scripted outcome")
    parser.add_argument("--repeats", type=int, default=0, help="time 1 to 100 complete repetitions")
    args = parser.parse_args()
    if not 0 <= args.repeats <= 100:
        parser.error("--repeats must be between 0 and 100")
    print(canonical(benchmark(details=args.details, repeats=args.repeats)))
