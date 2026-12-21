"""Repeat the deterministic peer checks offline."""

from premisewire import canonical

from . import study

if __name__ == "__main__":
    print(canonical(study()))
