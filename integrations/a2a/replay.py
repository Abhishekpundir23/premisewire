"""Exercise the A2A 1.0 response profile on two synthetic review desks.

Use the isolated environment in README.md. The SDK supplies generated messages,
ProtoJSON parsing and required-field validation. Transport is simulated locally.
"""

import os
import sys
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

_TASK = "82383ebd-2e9b-449c-bcb1-daa4c11cf349"
_CONTEXT = "ffa27e0e-87c7-431a-a7af-a03a05d112fc"
_ROUTE = dict(case_id="reviewtool", reviewer="mira", sender="build", recipient="desk", task=_TASK)
_REQUEST = "release-7"
_SLOTS = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]


def offline(event, args):
    if event.startswith("socket.") or event in ("http.client.connect", "subprocess.Popen"):
        raise RuntimeError("Local replay only")


def wire(value):
    return canonical(value).encode()


def response_for(artifact):
    # Build a real SDK message, then take it through both protobuf and ProtoJSON.
    output = ParseDict(artifact, Artifact())
    task = Task(
        id=_TASK,
        context_id=_CONTEXT,
        status=TaskStatus(state=TaskState.TASK_STATE_COMPLETED),
        artifacts=[output],
    )
    response = SendMessageResponse(task=task)
    validate_proto_required_fields(response)
    binary = response.SerializeToString(deterministic=True)
    restored = SendMessageResponse.FromString(binary)
    assert restored == response
    raw = MessageToJson(restored, indent=None, sort_keys=True).encode()
    assert project(raw) == artifact
    return raw, dict(
        artifact_json=len(wire(artifact)),
        artifact_proto=output.ByteSize(),
        task_json=len(wire(MessageToDict(task))),
        response_json=len(wire(MessageToDict(restored))),
        response_proto=len(binary),
        response_sdk_json=len(raw),
    )


def project(raw):
    return review_artifact(raw, task_id=_TASK, context_id=_CONTEXT)


@contextmanager
def denied(label):
    try:
        yield
    except WireError:
        return
    raise AssertionError(f"Expected refusal for {label}")


def check_profile(raw):
    original = decode(raw)
    task = original["task"]
    (artifact,) = task["artifacts"]
    (part,) = artifact["parts"]

    def replace_output(output):
        return wire(dict(task=dict(task, artifacts=[output])))

    # All four altered inputs can become the same generated SDK object.
    # Retaining raw bytes lets our application enforce a narrower contract.
    normalized = {
        "alias": replace_output(
            dict(artifact, parts=[dict(data=part["data"], media_type="application/json")])
        ),
        "empty_name": replace_output(dict(artifact, name="")),
        "null_metadata": replace_output(dict(artifact, metadata=None)),
        "unknown": replace_output(dict(artifact, unexpected=True)),
    }
    for name, mutation in normalized.items():
        parsed = parse_lenient(mutation, SendMessageResponse())
        assert MessageToDict(parsed) == original
        with denied(name):
            project(mutation)

    others = {
        "task": wire(dict(task=dict(task, id="another-task"))),
        "context": wire(dict(task=dict(task, contextId="another-context"))),
        "working": wire(dict(task=dict(task, status=dict(state="TASK_STATE_WORKING")))),
        "missing": wire(dict(task=dict(task, artifacts=[]))),
        "multiple": wire(
            dict(task=dict(task, artifacts=[artifact, dict(artifact, artifactId="second")]))
        ),
        "oneof": replace_output(dict(artifact, parts=[dict(part, text="another result")])),
        "duplicate_key": raw.replace(b'"task":', b'"task":null,"task":', 1),
        "oversize": raw.ljust(4097),
    }
    for name, mutation in others.items():
        with denied(name):
            project(mutation)
    assert project(raw.ljust(4096)) == artifact
    return dict(lossy=sorted(normalized), envelope=sorted(others))


def inputs(host):
    return dict(slots=_SLOTS, **{k: host[k] for k in ("feed", "pending", "packets", "expected")})


def run(root):
    left, notes = _write_case(root / "producer", "mira")
    right, _ = _write_case(root / "recipient", "mira")
    assert left["pending"].read_bytes() != right["pending"].read_bytes()
    source = ReviewExchange(left["database"], **_ROUTE)
    desk = ReviewExchange(right["database"], **_ROUTE)
    plain = source.offer(_REQUEST, **inputs(left))
    artifact = source.offer(_REQUEST, encoding="a2a", **inputs(left))
    assert artifact["parts"][0]["data"] == plain
    raw, sizes = response_for(artifact)
    sizes.update(offer_json=len(wire(plain)))
    refused = check_profile(raw)

    def confirm(probe):
        question = wire(probe)
        reply = wire(source.confirm(_REQUEST, question, **inputs(left)))
        sizes.update(probe_json=len(question), confirmation_json=len(reply))
        return reply

    def accept(output):
        return desk.accept(_REQUEST, output, confirm=confirm, encoding="a2a", **inputs(right))

    # These are well-formed SDK artifacts. The exchange checks the entire
    # selected artifact and route, including the task that produced the offer.
    (part,) = artifact["parts"]
    other = ReviewExchange(left["database"], **dict(_ROUTE, task="other-task"))
    invalid = {
        "projection": dict(artifact, parts=[dict(part, data=dict(plain, answer="extra"))]),
        "media": dict(artifact, parts=[dict(part, mediaType="text/plain")]),
        "second_part": dict(artifact, parts=[part, part]),
        "identifier": dict(artifact, artifactId="replacement"),
        "transplant": other.offer(_REQUEST, encoding="a2a", **inputs(left)),
    }
    for name, mutation in invalid.items():
        altered, _ = response_for(mutation)
        with denied(name):
            accept(project(altered))
        with denied("receipt for refused input"):
            desk.receipt(_REQUEST)
    refused["exchange"] = sorted(invalid)

    receipt = accept(project(raw))
    sizes["receipt_json"] = len(wire(receipt))
    assert verify_exchange_receipt(artifact, wire(receipt), encoding="a2a")
    values = desk.read(_REQUEST, confirm=confirm, **inputs(right))
    assert wire(values) == wire(review_values(_SLOTS, **right))
    assert values[0]["after"] == "supported" and values[1]["after"] is False

    _change("revoke", left, notes)
    assert wire(review_values(_SLOTS, **right)) == wire(values)
    with denied("read after producer revocation"):
        desk.read(_REQUEST, confirm=confirm, **inputs(right))
    restarted = ReviewExchange(right["database"], **_ROUTE)
    recovered = restarted.accept(
        _REQUEST, project(raw), confirm=None, encoding="a2a", **inputs(right)
    )
    assert recovered == receipt == restarted.receipt(_REQUEST)
    assert verify_exchange_receipt(artifact, wire(recovered), encoding="a2a")
    return dict(
        sdk=version("a2a-sdk"),
        protobuf=version("protobuf"),
        message=SendMessageResponse.DESCRIPTOR.full_name,
        sizes=sizes,
        refused=refused,
        checked_values=len(values),
        revoked_read_withheld=True,
        offline_retry_recovered=True,
    )


if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode):
        raise RuntimeError("Run with python -BI and assertions enabled")
    assert not any(name.endswith("API_KEY") for name in os.environ)
    assert version("a2a-sdk") == "1.4.1" and version("protobuf") == "7.37.0"
    sys.addaudithook(offline)
    repo = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(repo / "src"), str(repo)]
    from a2a.types import Artifact, SendMessageResponse, Task, TaskState, TaskStatus
    from a2a.utils.proto_utils import parse_lenient, validate_proto_required_fields
    from google.protobuf.json_format import MessageToDict, MessageToJson, ParseDict

    from examples.review_tool_demo import _change, _write_case
    from integrations.a2a.adapter import review_artifact
    from premisewire import WireError, canonical
    from premisewire.protocol import decode
    from premisewire.review_exchange import ReviewExchange, verify_exchange_receipt
    from premisewire.review_refs import review_values

    with TemporaryDirectory(prefix="pw-a2a-") as tmp:
        print(canonical(run(Path(tmp))))
