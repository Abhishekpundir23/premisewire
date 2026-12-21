"""Replay all brief exchanges, including deliberate changes to the messages."""

from premisewire import canonical

from . import study

if __name__ == "__main__":
    print(canonical(study()))
