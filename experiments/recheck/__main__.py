"""Replay release review decisions over saved synthetic observations."""

import argparse

from premisewire import canonical

from . import benchmark

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include all comparison decisions")
    print(canonical(benchmark(details=parser.parse_args().details)))
