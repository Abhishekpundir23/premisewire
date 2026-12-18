"""Persist only menu references. The receiver independently chooses and checks the report."""

import os
import re
import stat
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from .model import WireError
from .review_draft import _TOKEN, _parse
from .review_refs import MAX_DRAFT, MAX_SLOTS, _Report

_UNAVAILABLE = "Review checkpoint unavailable."


def _file(path: str | Path) -> Path:
    if (
        os.name != "posix"
        or not isinstance(path, str | Path)
        or str(path) in ("", "-")
        or "\0" in str(path)
        or not Path(path).name
    ):
        raise WireError(_UNAVAILABLE)
    return Path(path).absolute()


def _read(path: Path) -> bytes:
    # Bound the read even if the file grows after fstat. A named pipe must not
    # leave a restarted worker waiting for another process.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_DRAFT:
            raise WireError(_UNAVAILABLE)
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(MAX_DRAFT + 1)
        if len(data) != info.st_size or data.endswith(b"\n"):
            raise WireError(_UNAVAILABLE)
        return data
    finally:
        os.close(fd)


def _publish(path: Path, data: bytes) -> None:
    # Stage on the same filesystem. link installs the complete file only if
    # absent. Never replace a different draft on retry or concurrent publication.
    with NamedTemporaryFile(dir=path.parent, prefix=".pw-draft-") as staged:
        staged.write(data)
        staged.flush()
        os.fsync(staged.fileno())
        try:
            os.link(staged.name, path)
        except FileExistsError:
            if _read(path) != data:
                raise WireError(_UNAVAILABLE) from None
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def save_review_draft(
    path: str | Path, draft: str | bytes, offered: list[str], *, model_json: bool = False
) -> str:
    """Store a subset of the trusted menu in draft order. Return its SHA-256 hex digest."""
    target = _file(path)
    if (
        type(model_json) is not bool
        or type(offered) is not list
        or not 1 <= len(offered) <= MAX_SLOTS
        or any(type(t) is not str or not _TOKEN.fullmatch(t) for t in offered)
        or len(set(offered)) != len(offered)
    ):
        raise WireError("expected a distinct host reference menu and a boolean spacing option")
    tokens, wire = _parse(draft, model_json=model_json)
    chosen = set(tokens)
    if len(chosen) != len(tokens) or not chosen.issubset(offered):
        raise WireError("expected distinct references from the host menu")
    try:
        _publish(target, wire)
    except OSError:
        raise WireError(_UNAVAILABLE) from None
    return sha256(wire).hexdigest()


def resume_review_refs(path: str | Path, digest: str, slots: list[dict], **host) -> list[dict]:
    """Check a saved draft against an independent digest and a fresh, host-selected queue."""
    cells, _ = _resume(path, digest, slots, **host)
    return cells


def _resume(path, digest, slots, **host) -> tuple[list[dict], list[dict]]:
    """Keep the exact checked tickets for a host that must commit an arrival."""
    if type(digest) is not str or not re.fullmatch("[0-9a-f]{64}", digest):
        raise WireError(_UNAVAILABLE)
    try:
        report = _Report(slots, **host)
        wire = _read(_file(path))
        if sha256(wire).hexdigest() != digest:
            raise WireError(_UNAVAILABLE)
        return report.resolve(wire), report._pending
    except (WireError, OSError):
        raise WireError(_UNAVAILABLE) from None
