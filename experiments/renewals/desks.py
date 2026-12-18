"""Replace a retired historical report at two separately provisioned desks."""

from contextlib import contextmanager

from premisewire import WireError, canonical
from premisewire.observer import RunObserver
from premisewire.recheck import assess_review
from premisewire.review_desk import ReviewDesk
from premisewire.review_exchange import ReviewExchange, verify_exchange_receipt
from premisewire.review_outbox import ReviewOutbox
from premisewire.review_refs import review_values
from premisewire.tracked import TrackedTurnStore

from .cases import CASE, START, feed

_ROUTE = dict(recipient="release", task="build-7", case_id=CASE, reviewer="mira")
_SLOT = dict(id="report", field="status")
GOLD = [dict(**_SLOT, revision=2, after="supported", now="unverified")]


def require(ok, error):
    if not ok:
        raise ValueError(error)


@contextmanager
def refused(operation):
    try:
        yield
    except WireError:
        return
    raise ValueError(f"unexpected permission for {operation}")


class Desk:
    def __init__(self, root, base):
        root.mkdir()
        self.root = root
        self.db = root / "desk.db"
        TrackedTurnStore.create(self.db)
        self.observer = RunObserver(self.db)
        self.exchange = ReviewExchange(self.db, sender="build", **_ROUTE)
        opening = feed(START)
        self.observer.apply(opening, case_id=CASE, expected=opening["digest"])
        self.note = dict(
            id="report",
            instance="first",
            version=1,
            opening=self.head(),
            baseline=START["fingerprint"],
            select="status",
            grant="status",
            confirmed="status",
        )
        self.observer.apply(base, case_id=CASE, expected=base["digest"])
        self.since = self.head()
        self.prepare(base, revoked=False)

    def head(self):
        return self.observer.head(case_id=CASE)

    def prepare(self, target, *, revoked):
        """Recompute the historical cell. Separately assess continuity since the pass."""
        desk = ReviewDesk(self.db)
        reviewer = _ROUTE["reviewer"]
        pins = dict(case_id=CASE, expected=target["digest"])
        note = dict(self.note, version=2, grant="none") if revoked else self.note
        (row,) = desk.prepare(target, **pins, reviewer=reviewer, notes=[note])
        self.ticket = row["ticket"]
        pending = [dict(reviewer=reviewer, id="report", ticket=self.ticket)]
        packets = desk.explain_pending_reviews(target, **pins, pending=pending)
        # Use separate paths so stale tickets remain testable after replacement.
        folder = self.root / str(self.head()["revision"])
        folder.mkdir()
        local = dict(database=self.db, reviewer=reviewer, **pins)
        for key, data in (("feed", target), ("pending", pending), ("packets", packets)):
            path = folder / key
            path.write_text(canonical(data), encoding="utf-8")
            local[key] = path
        self.inputs = {k: local[k] for k in ("feed", "pending", "packets", "expected")}
        self.inputs["slots"] = [_SLOT]
        if revoked:
            with refused("revoked report"):
                review_values([_SLOT], **local)
        else:
            require(review_values([_SLOT], **local) == GOLD, "wrong historical answer")
        decisions = []
        for scope in ("status", "both"):
            result = assess_review(
                target,
                **pins,
                opening=self.since,
                baseline=self.since["fingerprint"],
                select=scope,
                grant="none" if revoked else scope,
                confirmed=scope,
            )
            decisions.append(result["action"])
        return decisions


class Handoff:
    """Count canonical UTF-8 exchange messages without retaining random private IDs."""

    def __init__(self, root, base):
        self.source = Desk(root / "build", base)
        self.target = Desk(root / "release", base)
        self.box = ReviewOutbox(self.source.db, sender="build")
        self.nonces = set()
        self.control = 0
        self.original = self.report("first")
        require(len(self.nonces) == 2 and not self.box.pending(), "invalid first read")
        self.control = 0  # All policies begin after the original arrival and read.

    def send(self, message):
        wire = canonical(message).encode()
        self.control += len(wire)
        return wire

    def report(self, request):
        def confirm(probe):
            require(probe["nonce"] not in self.nonces, "probe was replayed")
            self.nonces.add(probe["nonce"])
            reply = self.source.exchange.confirm(request, self.send(probe), **self.source.inputs)
            return self.send(reply)

        offer = self.send(self.box.issue(request, **_ROUTE, **self.source.inputs))
        receiver = self.target.exchange
        receipt = receiver.accept(request, offer, confirm=confirm, **self.target.inputs)
        require(verify_exchange_receipt(offer, self.send(receipt)), "arrival mismatch")
        fields = receiver.read(request, confirm=confirm, **self.target.inputs)
        require(fields == GOLD, "changed historical report")
        return receipt

    def retire(self, lost):
        receiver = self.target.exchange
        (job,) = self.box.pending()
        require(
            job["request"] == "first" and job["notice"]["id"] == self.original["id"],
            "unexpected withdrawal",
        )
        ack = self.send(receiver.withdraw("first", self.send(job["notice"])))
        if lost:
            self.box = ReviewOutbox(self.source.db, sender="build")
            require(self.box.pending() == [job], "withdrawal lost after reopening")
            second = self.send(receiver.withdraw("first", self.send(job["notice"])))
            require(second == ack, "different withdrawal reply on retry")
            ack = second
        require(
            self.box.acknowledge(job["sequence"], ack, recipient="release"), "unmatched withdrawal"
        )
        require(not self.box.pending(), "unacknowledged withdrawal")

    def finish(self, renew):
        receiver = self.target.exchange
        if renew:
            require(self.report("second") != self.original, "same receipt for replacement")
        else:
            with refused("held arrival"):
                receiver.receipt("second")
        require(len(self.nonces) == (4 if renew else 2), "wrong probe count")
        require(receiver.receipt("first") == self.original, "lost historical receipt")
        with refused("withdrawn read"):
            receiver.read("first", confirm=self._unexpected, **self.target.inputs)
        with refused("retired offer"):
            self.box.issue("first", **_ROUTE, **self.source.inputs)

    @staticmethod
    def _unexpected(probe):
        raise ValueError("contacted the producer for a withdrawn report")
