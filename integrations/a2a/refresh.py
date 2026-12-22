"""Deliver a fresh archive review in one completed A2A task. Optional SDK only."""

import sys
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode):
        raise RuntimeError("Run with python -BI and assertions enabled")

    def _offline(event, args):
        if event.startswith("socket.") or event in ("http.client.connect", "subprocess.Popen"):
            raise RuntimeError("Local replay only")

    sys.addaudithook(_offline)
    repo = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(repo / "src"), str(repo)]

from a2a.types import SendMessageResponse
from a2a.utils.proto_utils import parse_lenient, validate_proto_required_fields

from integrations.a2a.adapter import _MAX_RESPONSE
from integrations.a2a.raw import Route, _json, receive_packet, send_packet
from premisewire import WireError, canonical, refresh_build_answer, verify_build_refresh
from premisewire.protocol import decode


def send_refresh(
    previous, explanation, left, right, *, expected, bookmark, authority, lookup, route: Route
) -> bytes:
    """Send only the result of a new check under the sending host's authority."""
    report = refresh_build_answer(
        previous,
        explanation,
        left,
        right,
        expected=expected,
        bookmark=bookmark,
        authority=authority,
        lookup=lookup,
    )
    return send_packet(canonical(report).encode(), route)


def receive_refresh(
    raw, previous, explanation, left, right, *, expected, bookmark, authority, lookup, route: Route
) -> dict:
    """Select the host's exact delivery and compare with an independent live check."""
    packet = receive_packet(raw, route)
    return verify_build_refresh(
        packet,
        previous,
        explanation,
        left,
        right,
        expected=expected,
        bookmark=bookmark,
        authority=authority,
        lookup=lookup,
    )


def _route(number):
    def identifier(which):
        return str(uuid5(NAMESPACE_URL, f"urn:premisewire:refresh:{number}:{which}"))

    return Route(identifier("task"), identifier("context"), identifier("artifact"))


def _check(case, item, trial, number):
    from experiments.build_refresh.policies import Host

    route = _route(number)
    args = (
        canonical(item["old"]["answer"]).encode(),
        canonical(case["report"]).encode(),
        *case["series"],
    )
    options = dict(expected=case["host"], bookmark=item["bookmark"])
    source = Host(trial)
    raw = send_refresh(
        *args, **options, route=route, authority=source.authority, lookup=source.lookup
    )
    parsed = parse_lenient(decode(raw), SendMessageResponse())
    validate_proto_required_fields(parsed)
    binary = parsed.SerializeToString(deterministic=True)
    restored = SendMessageResponse.FromString(binary)
    assert restored == parsed and _json(restored) == raw
    packet = restored.task.artifacts[0].parts[0].raw

    def deliver(host, data=raw, destination=route):
        return receive_refresh(
            data, *args, **options, route=destination, authority=host.authority, lookup=host.lookup
        )

    local = Host(trial)
    checked = deliver(local)
    assert local.counts == source.counts and canonical(checked).encode() == packet
    assert checked["status"] == trial["status"] and checked["current"] == trial["current"]
    refused = Counter()

    def reject(label, data=raw, destination=route, *, schedule=trial, early=False):
        receiver = Host(schedule)
        try:
            deliver(receiver, data, destination)
        except WireError:
            if early:
                assert not sum(receiver.counts.values())
            refused[label] += 1
            return
        raise AssertionError(label)

    for field in ("task_id", "context_id", "artifact_id"):
        reject(field, destination=replace(route, **{field: "unrelated"}), early=True)
    reject("oversized", raw.ljust(_MAX_RESPONSE + 1), early=True)
    reject("trailing", send_packet(packet + b"\n", route))
    reject("historical", send_packet(args[0], route))
    wrong = "withdrawn" if checked["status"] == "current" else "current"
    altered = canonical(dict(checked, status=wrong)).encode()
    reject("status", send_packet(altered, route))
    # Even if the finding does not change, a new host generation makes
    # the old packet ineligible. Test the two hosts at different points.
    next_state = dict(trial["closing"], generation=99)
    reject("generation", schedule=dict(trial, opening=next_state, closing=next_state))
    if trial["opening"] != trial["closing"]:
        reject("settled", schedule=dict(trial, opening=trial["closing"]))
    return packet, len(raw), len(binary), refused


def run():
    """Replay the paired study through the pinned SDK with independent readers."""
    from experiments.build_explanation.cases import stamp
    from experiments.build_refresh.cases import STAMP, opening, pairs

    assert version("a2a-sdk") == "1.4.1" and version("protobuf") == "7.37.0"
    samples = list(pairs())
    assert stamp(samples) == STAMP
    digest = sha256()
    number = maximum = 0
    refused, sizes = Counter(), Counter()
    for pair in samples:
        case = opening(*pair)
        for item in case["openings"]:
            for trial in item["trials"]:
                number += 1
                packet, size, proto, negative = _check(case, item, trial, number)
                maximum = max(maximum, size)
                refused.update(negative)
                sizes.update(packet=len(packet), response_proto=proto, response_json=size)
                digest.update(packet + b"\n")
    assert number == 360 and refused["settled"] == 120 and sum(refused.values()) == 3000
    return dict(
        verified=number,
        sdk=version("a2a-sdk"),
        protobuf=version("protobuf"),
        response_limit=_MAX_RESPONSE,
        response_max=maximum,
        refused=refused,
        total_bytes=sizes,
        packet_digest=digest.hexdigest(),
    )


if __name__ == "__main__":
    print(canonical(run()))
