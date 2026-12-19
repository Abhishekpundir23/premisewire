"""Compare pending review methods on synthetic builds over five approved epochs."""

import argparse

from premisewire import canonical

from . import study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include each synthetic timeline")
    parser.add_argument("--measure", action="store_true", help="time three additional sweeps")
    print(canonical(study(**vars(parser.parse_args()))))
