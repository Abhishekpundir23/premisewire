"""Reproduce the deterministic session comparison without timing."""

from premisewire import canonical

from . import study

if __name__ == "__main__":
    print(canonical(study()))
