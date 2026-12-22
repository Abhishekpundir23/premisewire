"""Deliver one independently checked archive answer in one completed A2A task. Optional SDK only."""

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
from integrations.a2a.explanation import _prepare
from integrations.a2a.raw import Route, _json, receive_packet, send_packet
from premisewire import WireError, answer_build, canonical, explain_build, verify_build_answer
from premisewire.protocol import decode


def send_answer(explanation, left, right, *, expected, grant, lookup, route: Route) -> bytes:
    """Use the sending host's own permission and local projection."""
    answer = answer_build(explanation, left, right, expected=expected, grant=grant, lookup=lookup)
    return send_packet(canonical(answer).encode(), route)


def receive_answer(raw, explanation, left, right, *, expected, grant, lookup, route: Route) -> dict:
    """Check the route before opening the independently authorized local record."""
    packet = receive_packet(raw, route)
    return verify_build_answer(
        packet, explanation, left, right, expected=expected, grant=grant, lookup=lookup
    )


def _trial(series, report, scope, selection, record):
    left, right = series
    calls = 0

    def local():
        nonlocal calls
        calls += 1
        return record["row"]

    options = dict(expected=scope, grant=record["grant"], route=selection, lookup=local)
    expected = record["packet"].encode()
    raw = send_answer(report, left, right, **options)
    assert calls == 1
    response = parse_lenient(decode(raw), SendMessageResponse())
    validate_proto_required_fields(response)
    binary = response.SerializeToString(deterministic=True)
    restored = SendMessageResponse.FromString(binary)
    assert restored == response and _json(restored) == raw
    assert restored.task.artifacts[0].parts[0].raw == expected
    # Simulate the receiving host loading its own trusted records.
    a, b, ctx, grant, row = decode(canonical([left, right, scope, record["grant"], record["row"]]))
    reads = 0

    def read():
        nonlocal reads
        reads += 1
        return row

    def receive(wire, *, route=selection, host=ctx, permit=grant):
        return receive_answer(
            wire, report, a, b, expected=host, grant=permit, route=route, lookup=read
        )

    checked = receive(_json(restored))
    assert canonical(checked).encode() == expected and reads == 1
    refused = Counter()

    def reject(label, wire=raw, *, access=False, **kw):
        before = reads
        try:
            receive(wire, **kw)
        except WireError:
            assert reads == before + int(access)
            refused[label] += 1
            return
        raise AssertionError(label)

    for key in ("task_id", "context_id", "artifact_id"):
        reject(key, route=replace(selection, **{key: "another"}))
    reject("permission", permit=None)
    reject("attempt", host=dict(ctx, attempt=ctx["attempt"] + 1))
    reject("oversized", raw.ljust(_MAX_RESPONSE + 1))
    reject(
        "changed",
        send_packet(canonical(dict(checked, updated=None)).encode(), selection),
        access=True,
    )
    reject("appended", send_packet(expected + b"\n", selection), access=True)
    reject("other_type", send_packet(report, selection), access=True)
    row["revision"] += 1
    reject("replaced", access=True)
    return len(raw), len(binary), refused


def run():
    """Replay every verified record with the optional SDK and no network."""
    from experiments.build_answer.records import archive_rows
    from experiments.build_explanation.cases import STAMP, pairs, stamp

    assert version("a2a-sdk") == "1.4.1" and version("protobuf") == "7.37.0"
    rows = list(pairs())
    assert stamp(rows) == STAMP
    checked = 0
    largest = 0
    sizes, refused = Counter(), Counter()
    digest = sha256()
    for sample in rows:
        a, b, host, source = _prepare(sample)
        doc = explain_build(a, b, expected=host)
        if doc["question"] is None:
            continue
        for record in archive_rows(doc, *sample[2:]):
            # The host assigns distinct task and artifact identities for each reply.
            def route_id(which, base=source, revision=record["row"]["revision"]):
                return str(
                    uuid5(
                        NAMESPACE_URL, f"urn:premisewire:answer:{base.task_id}:{revision}:{which}"
                    )
                )

            selection = Route(route_id("task"), source.context_id, route_id("artifact"))
            size, proto, negative = _trial((a, b), canonical(doc).encode(), host, selection, record)
            packet = record["packet"].encode()
            sizes.update(packet=len(packet), response_json=size, response_proto=proto)
            refused.update(negative)
            largest = max(largest, size)
            digest.update(packet + b"\n")
            checked += 1
    assert checked == 1794 and len(refused) == 10 and set(refused.values()) == {checked}
    return dict(
        verified=checked,
        sdk=version("a2a-sdk"),
        protobuf=version("protobuf"),
        response_limit=_MAX_RESPONSE,
        response_max=largest,
        refused=refused,
        total_bytes=sizes,
        packet_digest=digest.hexdigest(),
    )


if __name__ == "__main__":
    print(canonical(run()))
