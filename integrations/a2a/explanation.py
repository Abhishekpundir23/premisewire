"""Send a checked build explanation in one completed A2A task. Optional SDK only."""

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

from a2a.types import Part, SendMessageResponse
from a2a.utils.proto_utils import parse_lenient, validate_proto_required_fields

from integrations.a2a.adapter import _MAX_RESPONSE
from integrations.a2a.raw import Route, _json, _response, receive_packet, send_packet
from premisewire import (
    WireError,
    canonical,
    explain_build,
    pin_build,
    review_build,
    verify_build_explanation,
)
from premisewire.protocol import decode


def send_explanation(left, right, *, expected, route: Route) -> bytes:
    """Send the result from the sender's independently bound local histories."""
    report = explain_build(left, right, expected=expected)
    return send_packet(canonical(report).encode(), route)


def receive_explanation(raw: bytes, left, right, *, expected, route: Route) -> dict:
    """Verify a complete response using the recipient's own route and capture context."""
    data = receive_packet(raw, route)
    return verify_build_explanation(data, left, right, expected=expected)


def _prepare(row):
    group, name, x, y = row
    a, b = x["captures"], y["captures"]
    host = pin_build(a, b, left_mode=x["mode"], right_mode=y["mode"])

    def identifier(which):
        return str(uuid5(NAMESPACE_URL, f"urn:premisewire:explanation:{group}:{name}:{which}"))

    return a, b, host, Route(identifier("task"), identifier("context"), identifier("artifact"))


def run():
    """Replay the fixed explanation study without contacting another service."""
    from experiments.build_explanation.cases import STAMP, pairs, stamp

    assert version("a2a-sdk") == "1.4.1" and version("protobuf") == "7.37.0"
    rows = list(pairs())
    assert stamp(rows) == STAMP
    sizes, refused = Counter(), Counter()
    widest = 0
    h = sha256()
    for origin, local in zip(rows, pairs(), strict=True):
        x, y, expected, source = _prepare(origin)
        a, b, host, route = _prepare(local)
        raw = send_explanation(x, y, expected=expected, route=source)
        response = parse_lenient(decode(raw), SendMessageResponse())
        validate_proto_required_fields(response)
        binary = response.SerializeToString(deterministic=True)
        restored = SendMessageResponse.FromString(binary)
        assert restored == response and _json(restored) == raw
        report = receive_explanation(raw, a, b, expected=host, route=route)
        packet = canonical(report).encode()
        assert restored.task.artifacts[0].parts[0].raw == packet
        h.update(packet + b"\n")
        widest = max(widest, len(raw))
        sizes.update(packet=len(packet), response_json=len(raw), response_proto=len(binary))

        def reject(label, data=raw, selection=route, context=host, left=a, right=b):
            try:
                receive_explanation(data, left, right, expected=context, route=selection)
            except WireError:
                refused[label] += 1
                return
            raise AssertionError(label)

        for field in ("task_id", "context_id", "artifact_id"):
            reject(field, selection=replace(route, **{field: "other"}))
        reject("attempt", context=dict(host, attempt=host["attempt"] + 1))
        reject("poll", left=[a[0], *a])
        reject("oversize", raw.ljust(_MAX_RESPONSE + 1))
        reject(
            "extra_part",
            _json(_response(route, restored.task.artifacts[0].parts[0], Part(text="Extra"))),
        )
        reject("noncanonical", send_packet(packet + b"\n", route))
        if report["question"]:
            report["question"]["jobs"].reverse()
        else:
            report["exact"]["shared"] += 1
        reject("changed", send_packet(canonical(report).encode(), route))

    # A valid build review is still the wrong application packet on this route.
    a, b, host, route = _prepare(rows[0])
    other = canonical(review_build(a, b, expected=host)).encode()
    try:
        receive_explanation(send_packet(other, route), a, b, expected=host, route=route)
    except WireError:
        pass
    else:
        raise AssertionError("Accepted another report type")
    too_long = replace(route, artifact_id="x" * _MAX_RESPONSE)
    try:
        send_explanation(a, b, expected=host, route=too_long)
    except WireError:
        pass
    else:
        raise AssertionError("Sent an oversized response")
    assert len(refused) == 9 and set(refused.values()) == {len(rows)}
    return dict(
        pairs=len(rows),
        sdk=version("a2a-sdk"),
        protobuf=version("protobuf"),
        refused=refused,
        wrong_format_refused=True,
        oversized_sender_refused=True,
        total_bytes=sizes,
        response_max=widest,
        response_limit=_MAX_RESPONSE,
        packet_digest=h.hexdigest(),
    )


if __name__ == "__main__":
    print(canonical(run()))
