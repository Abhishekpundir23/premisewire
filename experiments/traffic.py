"""Compare UTF-8 payload sizes, counting checkpoints both ways."""

import json

from premisewire import canonical, cursor, digest, load_packet, make_event, packet, parse, render


def size(data):
    return len(canonical(data).encode())


def main():
    policy, _ = parse("wire 1 check.1\nsource probe observed")
    sender = ()
    receiver = ()
    totals = {"full_packet": 0, "source_replay": 0, "delta_push": 0, "cursor_reply": 0}
    for n in range(1, 101):
        kind, value = ("assert", "observed") if n % 2 else ("retract", f"probe:{n - 1}")
        sender = (*sender, make_event(policy, sender, "probe", kind, value, f"Observation {n:03}"))
        base = cursor(policy, receiver)
        change = packet(policy, sender, base)
        totals["full_packet"] += size(packet(policy, sender))
        totals["source_replay"] += len(render(policy, sender).encode())
        totals["delta_push"] += size(change)
        totals["cursor_reply"] += size(base)
        receiver = load_packet(policy, receiver, canonical(change), writers=["probe"])
        if digest(policy, receiver) != digest(policy, sender):
            raise RuntimeError("delivery mismatch")
    print(json.dumps(totals, indent=2))


if __name__ == "__main__":
    main()
