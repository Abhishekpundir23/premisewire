"""Compare batch and incremental watch reports on fixed route schedules."""

import argparse

from premisewire import canonical

from . import study


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include each workload and digest")
    print(canonical(study(**vars(parser.parse_args()))))


if __name__ == "__main__":
    main()
