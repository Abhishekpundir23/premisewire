"""Replay authorized capture prefixes in every distinct delivery order."""

import argparse

from premisewire import canonical

from . import benchmark

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--details", action="store_true", help="include positions and turn outcomes"
    )
    print(canonical(benchmark(details=parser.parse_args().details)))
