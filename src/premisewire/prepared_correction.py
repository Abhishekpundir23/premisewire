"""Verify one historical edit once while keeping every answer check live."""

import os
from collections.abc import Callable
from threading import current_thread

from .correction_answer import (
    _ERROR,
    _check_packet,
    _current,
    _match,
    _render,
    _verified_edit,
)
from .correction_edit import CorrectionEdit
from .correction_target import _Latest
from .journal import Journal
from .journal_store import JournalStore
from .model import WireError


class _Reader:
    __slots__ = ("_active", "_busy", "_change", "_owner")

    def __init__(self, change):
        self._change = change
        self._owner = os.getpid(), current_thread()
        self._active = self._busy = False

    def __reduce__(self):
        raise TypeError("A prepared reader cannot be copied or saved.")

    def _check_owner(self):
        if self._change is None or self._owner != (os.getpid(), current_thread()):
            raise WireError(_ERROR)

    def __enter__(self):
        self._check_owner()
        if self._active:
            raise WireError(_ERROR)
        self._active = True
        return self

    def __exit__(self, *exc):
        self._check_owner()
        self._active = False
        self._change = self._owner = None

    def _read(self, current, latest, *, store=None, fetch=None):
        self._check_owner()
        if not self._active or self._busy:
            raise WireError(_ERROR)
        self._busy = True
        try:
            # Host callbacks can close the session during a grant check or fetch.
            return _current(
                self._change,
                current,
                latest,
                store=store,
                fetch=fetch,
                ensure_active=self._check_owner,
            )
        finally:
            self._busy = False

    def answer(self, current: Journal, *, latest: _Latest) -> dict:
        """Compute a new answer under a live display grant."""
        return self._read(current, latest)

    def render(self, current: Journal, *, latest: _Latest) -> str:
        """Render a newly checked answer without evidence or identifiers."""
        return _render(self._read(current, latest))

    def verify(self, answer: bytes, current: Journal, *, latest: _Latest) -> dict:
        """Compare exact peer bytes against a newly checked answer."""
        _check_packet(answer)
        return _match(answer, self._read(current, latest))

    def refresh(
        self,
        store: JournalStore,
        *,
        latest: _Latest,
        fetch: Callable[[str, str], bytes],
    ) -> dict:
        """Recover at most one suffix in a separately authorized store."""
        if type(store) is not JournalStore or not callable(fetch):
            raise WireError(_ERROR)
        return self._read(None, latest, store=store, fetch=fetch)


def prepare_correction(
    data: bytes,
    before: Journal,
    after: Journal,
    edit: CorrectionEdit,
    *,
    review_id: str,
    generation: int,
) -> _Reader:
    """Verify one approved edit and return a single-use context for repeated reads.

    Use on the preparing thread and process. The host authenticates the
    historical inputs and separately authorizes each display and journal
    transfer. Open a new context for a different review or after restart.
    """
    return _Reader(_verified_edit(data, before, after, edit, review_id, generation))
