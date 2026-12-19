"""Python evaluates Rego, Node reads only the two approved tables and job histories."""

import argparse
import subprocess
from pathlib import Path

from integrations.opa.adapter import LocalOPA
from premisewire import WireError, canonical
from premisewire.decision_table import offer_table, verify_table
from premisewire.protocol import decode

from ..contracts.scenarios import fixture, statuses
from ..interval.corpus import cases
from . import ARTIFACTS, artifacts, host


def _offers(case, store, evaluate):
    approvals = {v: host(case, v) for v in ARTIFACTS}
    stamps = {}
    for v, record in approvals.items():
        stamp = offer_table(
            lambda record=record: record, lambda: case.feed, store.__getitem__, rego=evaluate
        )
        stamps[v] = stamp.hex()
    return dict(feed=case.feed, approvals=approvals, stamps=stamps)


def _receipt(case, v, stamp, store, evaluate):
    return verify_table(
        bytes.fromhex(stamp),
        lambda: host(case, v),
        lambda: case.feed,
        store.__getitem__,
        rego=evaluate,
    )


def exchange(opa=None):
    evaluate = fixture if opa is None else LocalOPA(opa)
    store = artifacts(evaluate)
    eligible = [c for c in cases() if c.split == "test" and c.grant == "both"]
    offers = [_offers(case, store, evaluate) for case in eligible]
    # The companion process has no Rego source, expected answers or labels.
    payload = dict(
        offers=offers, files={pin: store[pin].decode("ascii") for pin in ARTIFACTS.values()}
    )
    peer = Path(__file__).with_name("peer.mjs")
    responses = decode(
        subprocess.run(
            ["node", str(peer)],
            input=canonical(payload).encode(),
            stdout=subprocess.PIPE,
            check=True,
            timeout=60,
        ).stdout
    )
    checked = stale = unchanged = 0
    for case, offer, reply in zip(eligible, offers, responses, strict=True):
        if reply["stamps"] != offer["stamps"] or reply["stale"] != "reject":
            raise ValueError("table receipt or refusal differs")
        for v, stamp in reply["stamps"].items():
            result = _receipt(case, v, stamp, store, evaluate)
            if result != reply["results"][v] or [
                a["status"] for a in result["answers"]
            ] != statuses(case.truth, v):
                raise ValueError("decision differs from the application or other reader")
            checked += 1
        try:
            _receipt(case, "v2", reply["stamps"]["v1"], store, evaluate)
        except WireError as error:
            if str(error) != "table delivery differs":
                raise
            stale += 1
            unchanged += int(reply["results"]["v1"]["answers"] == reply["results"]["v2"]["answers"])
    if (checked, stale, unchanged) != (144, 72, 39):
        raise ValueError("unexpected interoperation results")
    return dict(
        engine="fixture" if opa is None else "opa",
        checked_per_direction=checked,
        rejected_per_direction=stale,
        unchanged_rejections_per_direction=unchanged,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opa", type=Path, help="trusted OPA v1 executable")
    print(canonical(exchange(parser.parse_args().opa)))
