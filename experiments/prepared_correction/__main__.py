"""Replay prepared answers with Node.js, or run an isolated measurement pass."""

import argparse

from premisewire import canonical

from .study import measure, smoke

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--measure", choices=("latency", "memory"))
    parser.add_argument("--repeat", type=int, choices=range(3))
    args = parser.parse_args()
    if bool(args.measure) != (args.repeat is not None):
        parser.error("use --measure and --repeat together")
    result = measure(args.repeat, memory=args.measure == "memory") if args.measure else smoke()
    print(canonical(result))
