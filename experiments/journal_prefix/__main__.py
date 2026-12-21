"""Verify publication history and refusal parity in Python and JavaScript."""

from premisewire import canonical

from . import study

if __name__ == "__main__":
    print(canonical(study()))
