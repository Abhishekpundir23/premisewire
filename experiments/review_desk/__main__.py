"""Compare acknowledgement methods on simulated review displays."""

import argparse

from premisewire import canonical

from . import benchmark

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--details", action="store_true", help="include per-row activity and delivery outcomes"
    )
    print(canonical(benchmark(details=parser.parse_args().details)))
