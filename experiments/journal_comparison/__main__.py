"""Check a pair of independently implemented readers against the release application."""

from premisewire import canonical

from . import study

if __name__ == "__main__":
    print(canonical(study()))
