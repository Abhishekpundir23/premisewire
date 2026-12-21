"""Run both readers on the shipment histories."""

from premisewire import canonical

from .replay import study

if __name__ == "__main__":
    print(canonical(study()))
