"""Run a paired delivery comparison on a disposable queue."""

import argparse

from premisewire import canonical

from .study import study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage", action="store_true", help="include local SQLite file sizes")
    print(canonical(study(storage=parser.parse_args().storage)))
