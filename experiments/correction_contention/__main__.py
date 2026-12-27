"""Replay four local receivers. Save raw per-call timings only with --measure."""

import argparse

import premisewire as pw

from .study import study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true", help="run all 54 timed trials")
    print(pw.canonical(study(measure=parser.parse_args().measure)))
