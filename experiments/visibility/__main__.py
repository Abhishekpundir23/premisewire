"""Compare atomic delivery, event replay and lost boundaries."""

import argparse

from premisewire import canonical

from . import study


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--details", action="store_true", help="include paired outcomes by opening and order"
    )
    print(canonical(study(**vars(parser.parse_args()))))


if __name__ == "__main__":
    main()
