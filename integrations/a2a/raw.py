"""Bounded raw JSON packets in the local A2A response profile."""

from base64 import b64decode, b64encode
from dataclasses import dataclass

from a2a.types import Artifact, Part, SendMessageResponse, Task, TaskState, TaskStatus
from a2a.utils.proto_utils import validate_proto_required_fields
from google.protobuf.json_format import MessageToJson

from integrations.a2a.adapter import _MAX_RESPONSE, review_artifact
from premisewire import WireError

_MEDIA = "application/json"


@dataclass(frozen=True)
class Route:
    """Use the IDs from the receiving host's authenticated task registry."""

    task_id: str
    context_id: str
    artifact_id: str

    def __post_init__(self):
        for field in (self.task_id, self.context_id, self.artifact_id):
            if type(field) is not str or not field.strip():
                raise WireError("Expected explicit task, context and artifact IDs")


def _response(selection, *parts):
    task = Task(
        id=selection.task_id,
        context_id=selection.context_id,
        status=TaskStatus(state=TaskState.TASK_STATE_COMPLETED),
        artifacts=[Artifact(artifact_id=selection.artifact_id, parts=parts)],
    )
    return SendMessageResponse(task=task)


def _json(response):
    return MessageToJson(response, indent=None, sort_keys=True).encode()


def send_packet(packet: bytes, route: Route) -> bytes:
    """Encode one raw payload, enforcing the outer response budget too."""
    if type(packet) is not bytes or not packet or len(packet) > _MAX_RESPONSE:
        raise WireError("Expected one bounded raw packet")
    response = _response(route, Part(raw=packet, media_type=_MEDIA))
    validate_proto_required_fields(response)
    raw = _json(response)
    if len(raw) > _MAX_RESPONSE:
        raise WireError("Packet exceeds the review response limit")
    return raw


def receive_packet(raw: bytes, route: Route) -> bytes:
    """Check the envelope. The caller must still verify the returned payload."""
    artifact = review_artifact(raw, task_id=route.task_id, context_id=route.context_id)
    parts = artifact.get("parts", [])
    if len(parts) != 1 or type(parts[0].get("raw")) is not str:
        raise WireError("Expected exactly one raw packet")
    try:
        packet = b64decode(parts[0]["raw"], validate=True)
    except ValueError:
        raise WireError("Invalid raw packet encoding") from None
    expected = dict(
        artifactId=route.artifact_id,
        parts=[dict(raw=b64encode(packet).decode("ascii"), mediaType=_MEDIA)],
    )
    if artifact != expected:
        raise WireError("Artifact does not match its selection")
    return packet
