"""Read the narrow A2A response profile used in the offline exchange example."""

from a2a.types import SendMessageResponse
from a2a.utils.errors import InvalidParamsError
from a2a.utils.proto_utils import parse_lenient, validate_proto_required_fields
from google.protobuf.json_format import MessageToDict, ParseError

from premisewire import WireError, canonical
from premisewire.protocol import decode

_MAX_RESPONSE = 4096
_UNAVAILABLE = "Expected one completed review response for the selected task."


def review_artifact(wire: bytes, *, task_id: str, context_id: str) -> dict:
    """Project one artifact after checking an authenticated response against local IDs.

    The caller must still verify the entire artifact and its application payload.
    No authentication, version negotiation or transport takes place here.
    """
    if (
        type(wire) is not bytes
        or len(wire) > _MAX_RESPONSE
        or type(task_id) is not str
        or not task_id
        or type(context_id) is not str
        or not context_id
    ):
        raise WireError(_UNAVAILABLE)

    # The SDK can discard extra fields, accept aliases and omit defaults.
    # Check the original object, including the artifact, before projecting.
    try:
        original = decode(wire)
        before = canonical(original)
        response = parse_lenient(original, SendMessageResponse())
        validate_proto_required_fields(response)
        projected = MessageToDict(response)
        after = canonical(projected)
    except (InvalidParamsError, ParseError, ValueError, TypeError, OverflowError):
        raise WireError(_UNAVAILABLE) from None

    if before != after or len(response.task.artifacts) != 1:
        raise WireError(_UNAVAILABLE)
    artifact = projected["task"]["artifacts"][0]
    expected = dict(
        task=dict(
            id=task_id,
            contextId=context_id,
            status=dict(state="TASK_STATE_COMPLETED"),
            artifacts=[artifact],
        )
    )
    if projected != expected:
        raise WireError(_UNAVAILABLE)
    return artifact
