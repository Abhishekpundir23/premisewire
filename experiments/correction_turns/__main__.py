"""Replay a short example or time all 64 scheduled trials."""

import argparse

import premisewire as pw

from .study import study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true", help="time the full study locally")
    print(pw.canonical(study(measure=parser.parse_args().measure)))
