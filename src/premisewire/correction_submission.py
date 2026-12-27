"""Route a canonical correction reply. The envelope does not authenticate an action."""

from .build_refresh import _digest
from .correction_choices import _REPLY as _CHOICE
from .correction_choices import _local_id
from .correction_expansion import _REPLY as _EXPANDED
from .model import WireError
from .protocol import NAME, canonical, decode

_FORMAT = "premisewire/correction-submission/1"


def _conversation(value):
    if type(value) is not str or not NAME.fullmatch(value):
        raise WireError("expected a conversation identifier")


def _envelope(reply, conversation, stage):
    _conversation(conversation)
    if type(stage) is not str or stage not in ("short", "all", "expanded"):
        raise WireError("expected a correction stage")
    kind, key = (_EXPANDED, "display") if stage == "expanded" else (_CHOICE, "menu")
    if (
        type(reply) is not dict
        or reply.keys() != {"format", key, "selection"}
        or reply["format"] != kind
        or not _digest(reply[key])
    ):
        raise WireError("expected a correction reply for this stage")
    selection = reply["selection"]
    if selection is not None and not (stage == "short" and selection == "all"):
        if type(selection) is not str:
            raise WireError("expected an assertion ID or null")
        writer = selection.partition(":")[0]
        if not NAME.fullmatch(writer) or not _local_id(selection, writer):
            raise WireError("expected an assertion ID or null")
    return dict(format=_FORMAT, conversation=conversation, stage=stage, reply=reply)


def correction_submission(reply_bytes: bytes, *, conversation: str, stage: str) -> dict:
    """Attach the host's original conversation and stage to canonical private reply bytes."""
    if type(reply_bytes) is not bytes or not 0 < len(reply_bytes) <= 512:
        raise WireError("expected at most 512 bytes of correction reply")
    reply = decode(reply_bytes)
    envelope = _envelope(reply, conversation, stage)
    if canonical(reply).encode() != reply_bytes:
        raise WireError("expected canonical correction reply bytes")
    return envelope


def read_correction_submission(submission_bytes: bytes, *, conversation: str, stage: str) -> bytes:
    """Check the route and shape only. Verify the returned reply against the original action."""
    if type(submission_bytes) is not bytes or not 0 < len(submission_bytes) <= 1024:
        raise WireError("expected at most 1024 bytes of correction submission")
    packet = decode(submission_bytes)
    reply = packet.get("reply") if type(packet) is dict else None
    expected = _envelope(reply, conversation, stage)
    raw = canonical(reply).encode()
    if len(raw) > 512 or canonical(expected).encode() != submission_bytes:
        raise WireError("expected the original conversation and stage in canonical form")
    return raw
