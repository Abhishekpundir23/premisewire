"""Run two separate agents with a private database per role, using local pipes."""

import argparse

from premisewire import canonical

from . import benchmark

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include per-schedule outcomes")
    print(canonical(benchmark(details=parser.parse_args().details)))
