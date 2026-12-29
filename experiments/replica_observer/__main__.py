"""Run a small deterministic check or one isolated measurement pass."""

import argparse

from premisewire import canonical

from .study import MODES, measure, smoke

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", choices=MODES)
    parser.add_argument("--repeat", type=int, choices=range(3))
    args = parser.parse_args()
    if bool(args.measure) != (args.repeat is not None):
        parser.error("use --measure and --repeat together")
    print(canonical(measure(args.measure, args.repeat) if args.measure else smoke()))
