"""Measure recovery of a reviewer's queue after missing approved decisions."""

import argparse

from premisewire import canonical

from . import study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include all offline windows")
    parser.add_argument("--measure", action="store_true", help="time three recovery sweeps")
    print(canonical(study(**vars(parser.parse_args()))))
