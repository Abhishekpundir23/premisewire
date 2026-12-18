"""Interleave one real, nonwaiting writer at the checkpoint read on a second connection."""

import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical, review_checkpoint
from premisewire.review_delivery import ReviewDelivery
from premisewire.review_refs import review_refs

from .outbox import Outbox


def _attempt(change, host, notes):
    connect = sqlite3.connect

    def immediate(*args, **kwargs):
        return connect(*args, **(kwargs | {"timeout": 0}))

    with patch.object(sqlite3, "connect", immediate):
        try:
            _change(change, host, notes)
        except WireError as exc:
            error = exc.__cause__
            if (
                not isinstance(error, sqlite3.OperationalError)
                or error.sqlite_errorcode != sqlite3.SQLITE_BUSY
            ):
                raise
            return "busy"
        return "committed"


def _trial(root, coordinator, change):
    host, notes = _write_case(root / "review", "mira")
    slots = [dict(id="brief", field="status")]
    menu = review_refs(slots, **host)
    draft = root / "draft"
    digest = review_checkpoint.save_review_draft(draft, canonical(menu), menu)
    files = dict(checkpoint=draft, **{k: host[k] for k in ("feed", "pending", "packets")})
    worker = coordinator(**{k: host[k] for k in ("database", "case_id", "reviewer")})
    worker.enqueue("report", slots=slots, expected=host["expected"], digest=digest)
    read = review_checkpoint._read
    attempts = []

    def interrupted(path):
        attempts.append(_attempt(change, host, notes))
        return read(path)

    with patch.object(review_checkpoint, "_read", interrupted):
        try:
            receipt = worker.deliver("report", **files)
        except WireError:
            receipt = None

    (writer,) = attempts
    if writer == "busy":
        _change(change, host, notes)
    with closing(sqlite3.connect(host["database"])) as db:
        query = (
            "SELECT count(*) FROM review_deliveries WHERE state='accepted'"
            if coordinator is ReviewDelivery
            else "SELECT count(*) FROM app_recipient"
        )
        arrivals = db.execute(query).fetchone()[0]
    if arrivals != int(receipt is not None):
        raise AssertionError("receipt and recipient history disagree")
    if receipt is not None:
        worker.acknowledge("report", receipt)
    try:
        worker.read("report", **files)
    except WireError:
        readable = False
    else:
        readable = True
    return dict(change=change, writer=writer, arrivals=arrivals, readable=readable)


def run():
    results = {}
    for key, coordinator in (("delivery", ReviewDelivery), ("outbox", Outbox)):
        results[key] = []
        for change in ("revoke", "confirm", "publish"):
            with TemporaryDirectory() as tmp:
                results[key].append(_trial(Path(tmp), coordinator, change))
    return results


if __name__ == "__main__":
    print(canonical(run()))
