"""Replay the fixed study or measure the Python reader on a single Linux CPU."""

import argparse

from premisewire import canonical

from .study import study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true", help="time Python without the Node peer")
    print(canonical(study(**vars(parser.parse_args()))))
