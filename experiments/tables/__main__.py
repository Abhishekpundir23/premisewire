"""Check both portable release tables offline. Pass --opa to evaluate actual Rego."""

import argparse
from pathlib import Path

from premisewire import canonical

from . import study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opa", type=Path, help="trusted OPA v1 executable")
    parser.add_argument(
        "--details", action="store_true", help="include every synthetic fact combination"
    )
    args = parser.parse_args()
    result = study(args.opa)
    if not args.details:
        result.pop("rows")
    print(canonical(result))
