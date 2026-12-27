"""Run a small recovery check or collect the full backlog measurements."""

import argparse

import premisewire as pw

from .study import study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true", help="record all 36 trials locally")
    print(pw.canonical(study(measure=parser.parse_args().measure)))
