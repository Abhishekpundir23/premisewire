"""Check queue decisions or measure single versus batched review costs offline."""

import argparse

from premisewire import canonical

from . import benchmark, measure

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--details", action="store_true", help="include original notes and decisions")
    mode.add_argument("--measure", action="store_true", help="measure timing and peak allocations")
    parser.add_argument("--trials", type=int, help="timed repetitions per method (default 3)")
    parser.add_argument("--smoke", action="store_true", help="measure only three small queues")
    args = parser.parse_args()
    if args.measure:
        if args.trials is not None and args.trials < 1:
            parser.error("--trials must be positive")
        report = measure(trials=args.trials or 3, smoke=args.smoke)
    else:
        if args.smoke or args.trials is not None:
            parser.error("--smoke and --trials require --measure")
        report = benchmark(details=args.details)
    print(canonical(report))
