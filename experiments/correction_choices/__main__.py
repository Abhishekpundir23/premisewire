"""Compare full and short questions across both local readers."""

from premisewire import canonical

from .study import study

if __name__ == "__main__":
    print(canonical(study()))
