"""PWS1 transport for a complete correction submission on a message-oriented channel."""

from .correction_submission import (
    _CHOICE,
    _EXPANDED,
    _conversation,
    _envelope,
    read_correction_submission,
)
from .model import WireError
from .protocol import canonical, decode

_STAGES = ("short", "all", "expanded")
_MAGIC = b"PWS1"
_ERROR = "expected a complete PWS1 frame for the original conversation and stage"


def _header(conversation, stage):
    _conversation(conversation)
    if type(stage) is not str or stage not in _STAGES:
        raise WireError("expected a correction stage")
    return _MAGIC + bytes((_STAGES.index(stage), len(conversation))) + conversation.encode("ascii")


def pack_correction_submission(submission_bytes: bytes, *, conversation: str, stage: str) -> bytes:
    """Encode an exact canonical envelope. The host must authenticate the action separately."""
    reply = decode(
        read_correction_submission(submission_bytes, conversation=conversation, stage=stage)
    )
    digest = reply["display" if stage == "expanded" else "menu"]
    selection = reply["selection"]
    if selection is None:
        tail = bytes([0])
    elif selection == "all":
        tail = bytes([255])
    else:
        writer, sequence = selection.split(":")
        tail = bytes([len(writer)]) + writer.encode("ascii") + int(sequence).to_bytes(2, "big")
    return _header(conversation, stage) + bytes.fromhex(digest) + tail


def _selection(tail):
    if tail == bytes([0]):
        return None
    if tail == bytes([255]):
        return "all"
    if not 1 <= tail[0] <= 48 or len(tail) != 1 + tail[0] + 2:
        raise WireError(_ERROR)
    try:
        writer = tail[1:-2].decode("ascii")
    except UnicodeDecodeError:
        raise WireError(_ERROR) from None
    return f"{writer}:{int.from_bytes(tail[-2:], 'big')}"


def unpack_correction_submission(frame_bytes: bytes, *, conversation: str, stage: str) -> bytes:
    """Recover canonical submission bytes for the existing queue to verify against live inputs."""
    if type(frame_bytes) is not bytes or not 40 <= len(frame_bytes) <= 137:
        raise WireError(_ERROR)
    # Match every header byte against the host's independently supplied route.
    header = _header(conversation, stage)
    end = len(header) + 32
    if not frame_bytes.startswith(header) or len(frame_bytes) <= end:
        raise WireError(_ERROR)
    digest = frame_bytes[len(header) : end].hex()
    selection = _selection(frame_bytes[end:])
    if stage == "expanded":
        reply = dict(format=_EXPANDED, display=digest, selection=selection)
    else:
        reply = dict(format=_CHOICE, menu=digest, selection=selection)
    # Reuse the JSON grammar for assertion IDs, numeric bounds and Show all eligibility.
    return canonical(_envelope(reply, conversation, stage)).encode()
