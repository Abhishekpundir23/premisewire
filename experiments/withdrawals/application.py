"""Conventional durable control for one fixed workflow. No product outbox calls."""

import sqlite3
from contextlib import closing

from premisewire import WireError, canonical
from premisewire.protocol import decode
from premisewire.review_exchange import ReviewExchange, withdraw_exchange_offer


def _current(db, route, tickets, expected):
    # A small application can join its own saved dependency list to the live
    # authority on every poll instead of subscribing to updates. These tickets
    # are single-use and the publication cannot roll back in the experiment.
    for note in tickets:
        if not db.execute(
            """SELECT 1 FROM review_displays d JOIN observer_streams s USING(case_id)
               WHERE d.case_id=? AND d.reviewer=? AND d.note_id=? AND d.ticket=?
                 AND d.confirmed=0 AND d.digest=? AND s.digest=?""",
            (route["case_id"], route["reviewer"], note["id"], note["ticket"], expected, expected),
        ).fetchone():
            return False
    return True


class Application:
    """Save one original offer per recipient and request in the producer database."""

    def __init__(self, database, *, sender):
        self.database = database
        self.sender = sender

    def _connect(self):
        db = sqlite3.connect(self.database.as_uri() + "?mode=rw", uri=True)
        db.row_factory = sqlite3.Row
        return db

    def issue(self, request, *, case_id, reviewer, task, recipient, **inputs):
        route = dict(
            sender=self.sender, recipient=recipient, case_id=case_id, reviewer=reviewer, task=task
        )
        # The study provisions immutable files. The live SQL rows may change.
        tickets = decode(inputs["pending"].read_bytes())
        expected = inputs["expected"]
        offer = ReviewExchange(self.database, **route).offer(request, **inputs)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS app_offers (
                sequence INTEGER PRIMARY KEY, sender TEXT, recipient TEXT, request TEXT,
                route TEXT, offer TEXT, tickets TEXT, expected TEXT,
                done INTEGER DEFAULT 0, UNIQUE(sender,recipient,request))""")
            if not _current(db, route, tickets, expected):
                raise WireError("stale application offer")
            db.execute(
                """INSERT INTO app_offers(sender,recipient,request,route,offer,tickets,expected)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    self.sender,
                    recipient,
                    request,
                    canonical(route),
                    canonical(offer),
                    canonical(tickets),
                    expected,
                ),
            )
        return offer

    @staticmethod
    def _due(db, row):
        return not _current(db, decode(row["route"]), decode(row["tickets"]), row["expected"])

    def pending(self):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN")
            return [
                dict(
                    **decode(row["route"]),
                    sequence=row["sequence"],
                    request=row["request"],
                    notice=withdraw_exchange_offer(row["offer"]),
                )
                for row in db.execute(
                    "SELECT * FROM app_offers WHERE sender=? AND done=0 ORDER BY sequence",
                    (self.sender,),
                )
                if self._due(db, row)
            ]

    def acknowledge(self, sequence, acknowledgement, *, recipient):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM app_offers WHERE sequence=? AND sender=? AND recipient=?",
                (sequence, self.sender, recipient),
            ).fetchone()
            if not row or not self._due(db, row):
                raise WireError("wrong application route or state")
            source = ReviewExchange(self.database, **decode(row["route"]))
            source.verify_withdrawal(row["request"], row["offer"], acknowledgement)
            return (
                db.execute(
                    "UPDATE app_offers SET done=1 WHERE sequence=? AND done=0", (sequence,)
                ).rowcount
                == 1
            )
