"""Carry an exact journal comparison as one raw A2A part, using the optional SDK."""

import sys
from collections import Counter
from dataclasses import dataclass, replace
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

from integrations.a2a.adapter import _MAX_RESPONSE, review_artifact
from integrations.a2a.raw import Route, _json, _response, receive_packet, send_packet
from premisewire import Journal, WireError, canonical, compare_journals, parse, verify_comparison
from premisewire.protocol import decode

_MEDIA = "application/json"


@dataclass(frozen=True)
class Selection(Route):
    """The host supplies all six values independently of the received message."""

    goal: str
    left_target: str
    right_target: str

    def pins(self):
        return dict(left_target=self.left_target, right_target=self.right_target)


def send_comparison(left: Journal, right: Journal, selection: Selection) -> bytes:
    """Build a complete SDK response and withhold it if it exceeds the adapter limit."""
    report = compare_journals(left, right, selection.goal, **selection.pins())
    return send_packet(canonical(report).encode(), selection)


def receive_comparison(raw: bytes, left: Journal, right: Journal, selection: Selection) -> dict:
    """Check the original response, then verify exact bytes against the local pair."""
    packet = receive_packet(raw, selection)
    return verify_comparison(packet, left, right, selection.goal, **selection.pins())


def _selection(name, left, right, goal):
    # Deterministic IDs stand in for an authenticated local task registry.
    def identifier(kind):
        return str(uuid5(NAMESPACE_URL, f"urn:premisewire:comparison:{name}:{kind}"))

    return Selection(
        identifier("task"), identifier("context"), identifier("artifact"), goal, left.pin, right.pin
    )


def _refuse(counts, label, operation, *args):
    try:
        operation(*args)
    except WireError:
        counts[label] += 1
        return
    raise AssertionError(f"Expected refusal of {label}")


def _large():
    # A real 16-record save fits by itself. Wrapping it in ProtoJSON exceeds the cap.
    writer = "w" * 48
    lines = ["wire 1 broad", f"source {writer} passed"]
    lines.extend(f'{writer}:{i} + passed "Checked build {i}"' for i in range(1, 17))
    policy, events = parse("\n".join(lines) + "\n")
    save = dict(kind="commit", events=[e.id for e in events])
    left = Journal(policy, "qa", events, boundaries=[save])
    right = Journal(policy, "desk")
    route = _selection("large", left, right, "passed")
    payload = canonical(compare_journals(left, right, route.goal, **route.pins())).encode()
    raw = _json(_response(route, Part(raw=payload, media_type=_MEDIA)))
    assert len(payload) <= _MAX_RESPONSE < len(raw)
    refused = Counter()
    _refuse(refused, "sender", send_comparison, left, right, route)
    _refuse(refused, "receiver", receive_comparison, raw, left, right, route)
    return dict(packet_bytes=len(payload), response_bytes=len(raw), withheld=dict(refused))


def run():
    """Rebuild the two local histories separately from those used by the sender."""
    from experiments.journal_comparison.cases import cases

    assert _MAX_RESPONSE == 4096
    assert version("a2a-sdk") == "1.4.1" and version("protobuf") == "7.37.0"
    refused, sizes, commitments = Counter(), Counter(), sha256()
    lengths = []
    for source, local in zip(cases(), cases(), strict=True):
        send = _selection(source.name, source.left, source.right, source.goal)
        route = _selection(local.name, local.left, local.right, local.goal)
        raw = send_comparison(source.left, source.right, send)
        # Simulate the SDK's complete protobuf round trip at the sending desk.
        expected = compare_journals(source.left, source.right, source.goal, **send.pins())
        packet = canonical(expected).encode()
        part = Part(raw=packet, media_type=_MEDIA)
        response = parse_lenient(decode(raw), SendMessageResponse())
        validate_proto_required_fields(response)
        binary = response.SerializeToString(deterministic=True)
        restored = SendMessageResponse.FromString(binary)
        assert restored == response and _json(restored) == raw
        assert restored.task.artifacts[0].parts[0].raw == packet

        def receive(data, host=route, desk=local):
            return receive_comparison(data, desk.left, desk.right, host)

        report = receive(_json(restored))
        assert canonical(report).encode() == packet
        assert {key: report[key] for key in local.expected} == local.expected
        assert receive(raw.ljust(_MAX_RESPONSE)) == report
        lengths.append(len(raw))
        commitments.update(raw + b"\n")
        sizes.update(packet=len(packet), response_proto=len(binary), response_json=len(raw))

        for key, wrong in (
            ("task_id", "other-task"),
            ("context_id", "other-context"),
            ("artifact_id", "other-artifact"),
            ("goal", "verified"),
            ("left_target", "0" * 64),
            ("right_target", "0" * 64),
        ):
            _refuse(refused, key, receive, raw, replace(route, **{key: wrong}))

        verdict = report["verdict"]
        replacement = "same" if verdict["result"] == "different" else "different"
        changed = canonical(dict(report, verdict=dict(verdict, result=replacement))).encode()
        mutations = {
            "altered": (Part(raw=changed, media_type=_MEDIA),),
            "noncanonical": (Part(raw=packet + b"\n", media_type=_MEDIA),),
            "media_type": (Part(raw=packet, media_type="text/plain"),),
            "text": (Part(text=packet.decode(), media_type=_MEDIA),),
            "another_part": (part, Part(text="Extra")),
            "filename": (Part(raw=packet, media_type=_MEDIA, filename="extra.json"),),
        }
        for name, parts in mutations.items():
            modified = _json(_response(route, *parts))
            # Each would pass the outer task checks alone.
            review_artifact(modified, task_id=route.task_id, context_id=route.context_id)
            _refuse(refused, name, receive, modified)
        _refuse(refused, "alias", receive, raw.replace(b'"mediaType"', b'"media_type"'))
        _refuse(refused, "oversize", receive, raw.ljust(_MAX_RESPONSE + 1))

    assert len(lengths) == 32 and len(refused) == 14 and set(refused.values()) == {32}
    return dict(
        sdk=version("a2a-sdk"),
        protobuf=version("protobuf"),
        pairs=len(lengths),
        refused=dict(refused),
        refused_total=sum(refused.values()),
        total_bytes=dict(sizes),
        response_min=min(lengths),
        response_max=max(lengths),
        response_limit=_MAX_RESPONSE,
        large=_large(),
        response_sha256_lf=commitments.hexdigest(),
    )


if __name__ == "__main__":
    print(canonical(run()))
