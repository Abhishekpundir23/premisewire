# Should the reviewer ask for fewer records?

A studio has verified checksums for sixteen plates in a catalog. The gallery needs evidence that the studio finished and a correction to the publication embargo. Sending all of it in one compressed message costs more bytes. Asking just for missing records can take longer if it needs another round trip.

This is a **read-only experiment** in the checkout. Keep sending updates inline by default. The [installed journal APIs](journal-prefix.md) provide both delivery paths. Neither one makes a routing decision for you.

## Try the gallery

From the private checkout with PremiseWire installed, run the following commands.

```sh
python3 -m examples.journal_route_demo
python3 -m examples.journal_route_demo --json > gallery.json
```

On the test machine, sending everything cost 4,509 bytes. Asking cost 331 bytes including the request. At 100 Mbit/s the extra 2 ms in the second example outweighed those byte savings. The [example](../examples/journal_route_demo.py) checks the same separately pinned approval either way. Both paths reject a withdrawal that would cancel the gallery's license. Gzip sizes can vary across systems.

## Compare saved journals

Use two already trusted SQLite journals under one policy. A host must authorize reading both histories and verify their pins independently. The following example creates temporary copies from synthetic records. In a live comparison, supply the actual policy, store paths and pins.

```sh
d=$(mktemp -d)
python3 - "$d" <<'PY'
from pathlib import Path
import sys
from examples.journal_route_demo import SOURCE, TARGET, CACHE_TARGET, fixture
from premisewire import JournalStore
root = Path(sys.argv[1])
policy, opening, closing, local, _ = fixture()
(root / 'gallery.pw').write_text(SOURCE, encoding='utf-8')
(root / 'since').write_text(opening.pin)
for j, pin in ((closing, TARGET), (local, CACHE_TARGET)):
    db = JournalStore(root / (j.receiver + '.db'), policy, j.receiver)
    db.apply(j.update(), target=pin)
    (root / j.receiver).write_text(pin)
PY
python3 -m experiments.journal_route.compare "$d/gallery.pw" gallery "$d/gallery.db" \
  --since "$(cat "$d/since")" --target "$(cat "$d/gallery")" \
  --cache-store studio "$d/studio.db" --cache-target "$(cat "$d/studio")" \
  --mbps 100 --delay-us 0
```

The command opens both stores read-only, reproduces the receiving desk's opening at `--since` and checks the two targets. Omitting `--since` starts from an empty journal. Its successful JSON contains counts, timing projections and a choice. It sends no records and prints no evidence. Paths and pins may remain in shell history. A conflicting store or bad pin stops the comparison.

| Result | Interpretation |
| --- | --- |
| `route` | The choice using the receiving opening, the studio journal and the supplied link conditions. No reply size is available to the chooser. |
| `estimate_bytes` | Credit for sampled local evidence, a budget for inventory and packet headers, and a delay budget that includes a 150 µs allowance for work. These estimates have no guaranteed error bound. |
| `messages` | Raw and sent sizes, offering gzip level 6 per message and retaining it only when smaller. |
| `first` | Measured bytes and projected transfer time including the actual specified extra delay, excluding computation. |
| `with_retry` | One lost reply. Keep the request and the original local journal. Only the retained response crosses twice. |
| `regret_ns` | Extra projected nanoseconds from choosing the more expensive route for that row, zero when the chosen route is at least as good. |

Set `--mbps` to a whole number between 1 and 10,000. Set `--delay-us` to the extra request delay in microseconds, between zero and 10,000,000. Use zero only when the inventory can share a request. Both projections assume equal rates in both directions. They exclude the common connection and request costs, CPU, storage, authentication and acknowledgments.

## What the receiver can know

The [fixed rule](../experiments/journal_route/PLAN.md) counts distinct samples of new evidence already available at the studio. It ignores incomplete 64-byte blocks. A sample can miss repetition elsewhere, especially when a second writer copied the same attachment. The rule may request fewer bytes and still take longer.

```sh
python3 -m experiments.journal_route.ambiguity
python3 -m experiments.journal_route > routes.json
```

The first command runs a separate illustration built after the [18-history comparison](../experiments/journal_route/RESULTS.md). Both senders have a 2,144-byte uncompressed update. The same studio records and opening lead to the same choice. On this machine, partial delivery cost 1,198 bytes either way. Sending everything cost 946 bytes if the archive repeated the studio's evidence and 1,707 if the archive supplied distinct evidence. No rule restricted to these identical inputs can always choose the smaller compressed exchange.

The second command requires Node.js 22 or later. It checks the [Python](../experiments/journal_route/select.py) and [Node](../experiments/journal_route/peer.mjs) choices, messages, retries and opposing withdrawals on all four link profiles. A refusal is final for that attempt. Recheck the history and approval independently before any new exchange.
