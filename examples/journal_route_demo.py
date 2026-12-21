"""Compare two ways to deliver a correction before a gallery publishes its catalog."""

import argparse
from dataclasses import replace
from hashlib import sha256

from experiments.journal_route.compare import compare
from premisewire import Journal, Watch, WireError, canonical, parse

PLATES = [f"plate{i}" for i in range(1, 17)]
SOURCE = f"""wire 1 gallery
source studio {" ".join(PLATES)}
source rights licensed embargo
rule complete ready <- {" & ".join(PLATES)}
rule allow publish <- licensed & ready
rule hold !publish <- embargo
"""
# These two fixture pins stand in for independently trusted approvals.
TARGET = "5be943fc12fa3d6e34ce3a6db0456e0ad3400adfcce1853f38e09c8be6fc2a15"
CACHE_TARGET = "a914307e6fe0425019de63adb6d84633426880a462d24f45ef837ae05f7a1bde"


def fixture():
    """Return the policy, reviewer opening, approval, studio copy and competing closing."""
    rows = ['rights:1 + licensed "Catalog 42 approved."']
    for i, plate in enumerate(PLATES, 1):
        # Synthetic checksums for seven image sizes. No image files are needed.
        digests = [sha256(f"{plate}-{n}".encode()).hexdigest() for n in range(7)]
        rows.append(f'studio:{i} + {plate} "Exports {" ".join(digests)}"')
    rows += [
        'rights:2 + embargo "Hold catalog 42."',
        'rights:3 - rights:2 "The hold was for catalog 24."',
    ]
    policy, events = parse(SOURCE + "\n".join(rows))
    cuts = [
        dict(kind="commit", events=["rights:1"]),
        dict(kind="commit", events=[e.id for e in events[1:-2]]),
        dict(kind="commit", events=["rights:2"]),
        dict(kind="commit", events=["rights:3"]),
    ]
    opening = Journal(policy, "gallery", events[:1], boundaries=cuts[:1])
    closing = Journal(policy, "gallery", events, boundaries=cuts)
    local = Journal(policy, "studio", events[1:-2], boundaries=cuts[1:2])
    change = replace(events[-1], value="rights:1", evidence="Approval was for catalog 24.")
    alternate = Journal(policy, "gallery", (*events[:-1], change), boundaries=cuts)
    return policy, opening, closing, local, alternate


def _refused(apply, *args, **kwargs):
    try:
        apply(*args, **kwargs, target=TARGET)
    except WireError:
        return True
    raise RuntimeError("the competing correction was accepted")


def run():
    _, opening, closing, local, alternate = fixture()
    if (closing.pin, local.pin) != (TARGET, CACHE_TARGET):
        raise RuntimeError("gallery or studio history differs from its approval")
    watch = Watch(opening, ["publish"])
    _, approved = watch.follow(closing, target=TARGET)
    _, competing = watch.follow(alternate, target=alternate.pin)
    # Both histories are internally valid. Only the first matches the gallery's approval.
    request = opening.inventory(local)
    frame, suffix = alternate.supply(opening, request)
    return dict(
        plates=len(PLATES),
        approved=approved["answers"]["publish"]["after"],
        competing=competing["answers"]["publish"]["after"],
        conflict=approved["answers"]["publish"]["findings"]["conflict"],
        refused=dict(
            inline=_refused(opening.apply, alternate.update(opening.pin)),
            partial=_refused(opening.apply_partial, frame, local=local, suffix=suffix),
        ),
        shared=compare(opening, closing, local, mbps=100, delay_us=0),
        separate=compare(opening, closing, local, mbps=100, delay_us=2000),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--json", action="store_true", help="include message sizes and retry costs")
    args = parser.parse_args(argv)
    data = run()
    if args.json:
        print(canonical(data))
        return
    print(f"Gallery  |  Catalog 42  |  Studio has checksums for {data['plates']} plates.")
    print("The embargo was for catalog 24. Removing it lets the gallery publish.")
    print("Both routes refused the competing correction that withdrew approval instead.")
    print("First delivery at 100 Mbit/s with optional gzip per message")
    for name in ("shared", "separate"):
        row = data[name]
        inline, partial = row["first"]["inline"], row["first"]["partial"]
        print(
            f"{name:<9} +{row['delay_us'] / 1000:.0f} ms   "
            f"inline {inline['bytes']} B ({inline['projected_ns'] / 1e6:.3f} ms)   "
            f"partial {partial['bytes']} B ({partial['projected_ns'] / 1e6:.3f} ms)   "
            f"choice {row['route']}"
        )
    print(
        "Projected transfer time includes the extra request delay and excludes CPU and acknowledgments."
    )


if __name__ == "__main__":
    main()
