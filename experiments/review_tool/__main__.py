"""Compare MCP review calls with the verified CLI queue and job records."""

import argparse

from premisewire import canonical

from . import benchmark

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--details", action="store_true", help="include projected rows and byte counts"
    )
    print(canonical(benchmark(details=parser.parse_args().details)))
