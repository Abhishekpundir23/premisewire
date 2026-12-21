"""Check a local prediction archive against the frozen prompt set."""

import argparse
from pathlib import Path

from premisewire import canonical
from premisewire.protocol import decode

from .language import score

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    args = parser.parse_args()
    print(canonical(score(decode(args.predictions.read_bytes()))))
