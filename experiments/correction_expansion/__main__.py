"""Replay the correction expansion comparison with two local readers."""

from premisewire import canonical

from .study import study

if __name__ == "__main__":
    print(canonical(study()))
