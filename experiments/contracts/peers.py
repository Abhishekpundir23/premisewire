"""Recompute the same deliveries in Node.js (Wire) and Python (Rego)."""

import argparse
import subprocess
from collections import Counter
from pathlib import Path

from integrations.opa.adapter import LocalOPA
from premisewire import WireError, canonical
from premisewire.protocol import decode
from premisewire.review_contract import offer_contract, verify_contract

from .scenarios import PINS, files, fixture, plans


def _offer(t, store, evaluate):
    stamp = offer_contract(lambda: t.sent, lambda: t.before, store.__getitem__, rego=evaluate)
    return dict(before=t.before, after=t.after, sent=t.sent, live=t.live, stamp=stamp.hex())


def _verify(t, stamp, store, evaluate):
    try:
        return verify_contract(
            bytes.fromhex(stamp), lambda: t.live, lambda: t.after, store.__getitem__, rego=evaluate
        )
    except WireError as exc:
        if str(exc) != "contract delivery differs":
            raise
        return {"action": "reject"}


def exchange(opa=None):
    """Only include schedules with both histories present and a stable receiving grant."""
    evaluate = fixture if opa is None else LocalOPA(opa)
    store = files()
    selected = [t for t in plans() if t.scenario not in ("missing", "withdraw", "at_use")]
    offers = [_offer(t, store, evaluate) for t in selected]
    data = dict(
        policies={pair["wire"]: store[pair["wire"]].decode() for pair in PINS.values()},
        offers=offers,
    )
    peer = Path(__file__).with_name("peer.mjs")
    rows = decode(
        subprocess.run(
            ["node", str(peer)],
            input=canonical(data).encode(),
            stdout=subprocess.PIPE,
            check=True,
            timeout=60,
        ).stdout
    )
    checked = 0
    rejected = Counter()
    for trial, offer, row in zip(selected, offers, rows, strict=True):
        different = offer["stamp"] != row["stamp"]
        if different != (trial.scenario == "split"):
            raise ValueError("unexpected disagreement at issuance")
        result = _verify(trial, row["stamp"], store, evaluate)
        if result != row["result"]:
            raise ValueError("engines disagree about the delivery")
        if trial.scenario == "aligned":
            if [a["status"] for a in result["answers"]] != trial.expected:
                raise ValueError("engines disagree with original job records")
            checked += 1
        elif result == {"action": "reject"}:
            rejected[trial.scenario] += 1
        else:
            raise ValueError("an outdated or divergent handoff was accepted")
    return dict(
        engine="fixture" if opa is None else "opa",
        checked_per_direction=checked,
        rejected_per_direction=dict(rejected),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opa", type=Path, help="trusted OPA v1 executable")
    print(canonical(exchange(parser.parse_args().opa)))
