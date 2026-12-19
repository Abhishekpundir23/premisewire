"""Compare authorized policy queues and withdrawals in Python and Node.js."""

import argparse

from premisewire import canonical

from . import study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include every synthetic handoff")
    args = parser.parse_args()
    result = study()
    if not args.details:
        result.pop("rows")
    print(canonical(result))
