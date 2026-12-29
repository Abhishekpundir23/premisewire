"""New follow-up sequences generated independently of journal timing or outputs."""

from dataclasses import dataclass
from itertools import product
from random import Random

from ..correction_edits.cases import Case


@dataclass(frozen=True)
class Sequence:
    case: Case
    second_passed: bool
    audit_first: bool

    def reports(self):
        value = "item.pass" if self.second_passed else "!item.pass"
        pair = [
            ("audit", "assert", value, "Second check on the daily ledger."),
            ("qa", "assert", "nearby.pass", "Checked the weekly ledger."),
        ]
        return pair if self.audit_first else pair[::-1]

    def reference(self, step):
        """Count the surviving reports, without reading a verdict from either peer."""
        active = []
        if not self.case.withdraw:
            active.append(not self.case.passed)
        if self.case.agrees:
            active.append(self.case.passed)
        if 2 <= step <= 7 or (step == 1 and self.audit_first):
            active.append(self.second_passed)
        status = {
            (False, False): "unknown",
            (False, True): "refuted",
            (True, False): "supported",
            (True, True): "conflict",
        }[True in active, False in active]
        return status, active.count(True), active.count(False)


def sequences():
    result = []
    for i, (passed, agrees, withdraw, extra, first) in enumerate(product((False, True), repeat=5)):
        case = Case(
            f"ledger-{i}", "daily ledger", "weekly ledger", passed, agrees, withdraw, bool(i % 2)
        )
        result.append(Sequence(case, extra, first))
    Random(85001).shuffle(result)
    return result
