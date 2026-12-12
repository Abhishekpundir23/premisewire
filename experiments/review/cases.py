"""Synthetic reports with one intended reading and one plausible error per row."""

from typing import NamedTuple


class Report(NamedTuple):
    id: str
    atom: str
    text: str
    truth: str
    error: str


class Case(NamedTuple):
    source: str
    goal: str
    reports: tuple[Report, ...]


# A qualified target is shorthand for a withdrawal, including in the error column.
CASES = (
    Case(
        """wire 1 print
source editor proof.approved
source stock paper.ready
rule print press.ready <- proof.approved & paper.ready
rule empty !press.ready <- !paper.ready
""",
        "press.ready",
        (
            Report("editor:1", "proof.approved", "Still reading the proof.", "unclear", "yes"),
            Report("editor:2", "proof.approved", "I approve proof B.", "yes", "no"),
            Report("stock:1", "paper.ready", "The paper is loaded.", "yes", "unclear"),
            Report(
                "editor:3",
                "proof.approved",
                "Withdraw my approval in note 2.",
                "report:editor:2",
                "yes",
            ),
        ),
    ),
    Case(
        """wire 1 pickup
source gate gate.open
source crew crew.ready
source relief backup.ready
rule main pickup.ready <- gate.open & crew.ready
rule backup pickup.ready <- gate.open & backup.ready
rule blocked !pickup.ready <- !gate.open
gate:1 + gate.open "Day shift opened the gate"
gate:2 + !gate.open "Night shift reports the gate closed"
""",
        "pickup.ready",
        (
            Report("crew:1", "crew.ready", "Crew is ready to go.", "yes", "no"),
            Report("relief:1", "backup.ready", "Backup team called off.", "no", "yes"),
            Report("crew:2", "crew.ready", "Reconfirming crew readiness.", "yes", "unclear"),
            Report(
                "gate:1",
                "gate.open",
                "Retract the day shift opening record.",
                "event:gate:1",
                "event:gate:2",
            ),
        ),
    ),
    Case(
        """wire 1 trial
source sales account.enabled
source billing fee.received
source offers waiver.approved
source support pause.requested
rule paid billing.clear <- fee.received
rule waived billing.clear <- waiver.approved
rule proceed trial.ready <- account.enabled & billing.clear
rule pause !trial.ready <- pause.requested
""",
        "trial.ready",
        (
            Report("sales:1", "account.enabled", "The account is active.", "yes", "unclear"),
            Report("billing:1", "fee.received", "No payment received.", "no", "yes"),
            Report("offers:1", "waiver.approved", "We approved a fee waiver.", "yes", "no"),
            Report("support:1", "pause.requested", "Customer wants a pause.", "yes", "unclear"),
        ),
    ),
    Case(
        """wire 1 venue
source lobby room.available
source app room.available
source ops cleanup.done
source manager alternate.approved
rule normal meeting.ready <- room.available & cleanup.done
rule alternate meeting.ready <- alternate.approved
rule full !meeting.ready <- !room.available & !alternate.approved
""",
        "meeting.ready",
        (
            Report("lobby:1", "room.available", "Boardroom is free.", "yes", "no"),
            Report("app:1", "room.available", "Boardroom already booked.", "no", "yes"),
            Report("ops:1", "cleanup.done", "Checking on cleanup.", "unclear", "yes"),
            Report(
                "manager:1", "alternate.approved", "I approve the alternate venue.", "yes", "no"
            ),
        ),
    ),
)
