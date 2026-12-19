"""Replay saved reviews across rule updates and interruptions on synthetic builds."""

import argparse

from premisewire import canonical

from . import study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--details", action="store_true", help="include individual synthetic reviews"
    )
    parser.add_argument("--measure", action="store_true", help="time three additional sweeps")
    print(canonical(study(**vars(parser.parse_args()))))
