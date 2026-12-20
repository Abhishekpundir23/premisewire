"""Check watched answers, active evidence and rule counts after every correction."""

import argparse

from premisewire import canonical

from . import study


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include every transfer interval")
    print(canonical(study(**vars(parser.parse_args()))))


if __name__ == "__main__":
    main()
