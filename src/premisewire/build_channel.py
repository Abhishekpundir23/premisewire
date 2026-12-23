"""Bounded, one-request-per-connection transport for a private local worker."""

import os
import socket
import stat
from collections.abc import Callable
from pathlib import Path
from time import monotonic

from .build_worker import MAX_BUILD_READ, _request
from .model import WireError


def _address(channel):
    if os.name != "posix" or not hasattr(socket, "AF_UNIX"):
        raise WireError("build worker requires Unix domain sockets")
    path = Path(channel)
    if (
        not path.is_absolute()
        or ".." in path.parts
        or b"\0" in os.fsencode(path)
        or len(os.fsencode(path)) > 103
    ):
        raise WireError("expected a short absolute worker socket path")
    parent = path.parent.lstat()
    if (
        not stat.S_ISDIR(parent.st_mode)
        or parent.st_uid != os.geteuid()
        or stat.S_IMODE(parent.st_mode) != 0o700
    ):
        raise WireError("use a dedicated owner-only directory with mode 0700")
    return path


def _check_channel(path, bound):
    current = _address(path).lstat()
    if not os.path.samestat(bound, current) or stat.S_IMODE(current.st_mode) != 0o600:
        raise WireError("worker channel changed")


def _exchange(peer, handler, timeout, path, bound):
    deadline = monotonic() + timeout

    def remaining():
        seconds = deadline - monotonic()
        if seconds <= 0:
            raise TimeoutError
        peer.settimeout(seconds)

    # The reader closes its write half. Do not dispatch a parseable prefix.
    data = bytearray()
    while len(data) <= MAX_BUILD_READ:
        remaining()
        chunk = peer.recv(MAX_BUILD_READ + 1 - len(data))
        if not chunk:
            break
        data.extend(chunk)
    request = bytes(data)
    _request(request)
    _check_channel(path, bound)
    remaining()
    response = handler(request)
    if type(response) is not bytes or not 0 < len(response) <= MAX_BUILD_READ:
        raise WireError("invalid worker response")
    _check_channel(path, bound)
    remaining()
    peer.sendall(response)


def serve_build_worker(
    channel: str | Path,
    handler: Callable[[bytes], bytes],
    *,
    requests: int = 1,
    timeout: float = 3.0,
    ready: Callable[[], None] | None = None,
) -> None:
    """Serve a finite number of local connections, each with an elapsed I/O budget.

    The host supplies a trusted handler such as answer_build_read bound to a
    fixed journal. Every accepted connection spends a slot, even on failure.
    A timeout bounds idle accept and socket I/O. It cannot interrupt a handler.
    """
    if (
        type(requests) is not int
        or not 1 <= requests <= 256
        or type(timeout) not in (int, float)
        or not 0.001 <= timeout <= 30
        or not callable(handler)
        or (ready is not None and not callable(ready))
    ):
        raise WireError("expected 1–256 worker requests and a timeout of 1–30000 ms")
    try:
        path = _address(channel)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            # bind must fail if anything already occupies this name. Never
            # unlink an old channel or its replacement on another run's behalf.
            server.bind(os.fsencode(path))
            bound = path.lstat()
            if not stat.S_ISSOCK(bound.st_mode):
                raise WireError("could not establish the worker socket")
            try:
                path.chmod(0o600)
                server.listen(4)
                server.settimeout(timeout)
                if ready is not None:
                    ready()
                for _ in range(requests):
                    peer, _ = server.accept()
                    with peer:
                        try:
                            _exchange(peer, handler, timeout, path, bound)
                        except (WireError, OSError):
                            # No diagnostic, partial answer or second attempt.
                            continue
            finally:
                try:
                    if os.path.samestat(bound, path.lstat()):
                        path.unlink()
                except FileNotFoundError:
                    pass
    except (OSError, UnicodeError, OverflowError):
        raise WireError("local build worker unavailable or idle timeout expired") from None
