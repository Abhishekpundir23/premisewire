"""Replay receiver journals over every partition of the synthetic histories."""

import argparse

from premisewire import canonical

from . import study


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include one row per saved opening")
    print(canonical(study(**vars(parser.parse_args()))))


if __name__ == "__main__":
    main()
