"""Compare byte costs and verify the same queue behavior in all three paths."""

import argparse

from premisewire import canonical

from .study import study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--measure", action="store_true", help="include local timing and file sizes"
    )
    print(canonical(study(measure=parser.parse_args().measure)))
