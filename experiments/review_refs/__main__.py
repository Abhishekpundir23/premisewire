"""Compare report delivery by copy, exact comparison, references and a host template."""

import argparse

from premisewire import canonical

from . import benchmark

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--details", action="store_true", help="include each synthetic draft and result"
    )
    print(canonical(benchmark(details=parser.parse_args().details)))
