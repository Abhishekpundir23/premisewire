"""Compare display decisions at the same boundary, regardless of reads taken."""

from collections import Counter
from copy import deepcopy

from ..build_explanation.cases import stamp
from ..journal.schedules import require
from .cases import reply


class Host:
    """A simulated mutable authority and independently selected current journals."""

    def __init__(self, trial):
        self.trial = trial
        self.state = deepcopy(trial["opening"])
        self.reads = ""

    def advance(self, phase):
        if self.trial["at"] == phase:
            self.state.update(deepcopy(self.trial["closing"]))

    def authority(self):
        self.reads += "A"
        return self.state

    def _read(self, key, phase, permission):
        self.reads += "2" if phase == 2 else "1"
        self.advance(phase)
        fault = self.trial["fault"]
        if fault == f"offline-{phase}":
            raise OSError("archive offline")
        if fault == f"target-{phase}" or permission["target"] != self.trial["targets"][key]:
            raise OSError("journal does not match the permitted target")
        row = self.trial["rows"][key]
        if fault == f"row-{phase}":
            return dict(row, revision=row["revision"] + 1)
        return deepcopy(row)

    def lookup(self, permission):
        return self._read("first", 3 if "1" in self.reads else 1, permission)

    def next_lookup(self, permission):
        return self._read("second", 2, permission)

    def callbacks(self):
        return dict(authority=self.authority, lookup=self.lookup, next_lookup=self.next_lookup)


def local(policy, case, host):
    """Two scripts trust the accepted first row and checked table of outcomes."""
    old = case["old"]
    if policy == "cache":
        return old["answer"]
    require(policy in ("second", "guarded"), "unrecognized comparison")
    start = deepcopy(host.authority())
    primary, secondary = start["first"], start["second"]
    context = case["report"]["context"]
    if policy == "guarded":
        # Check the cached first row against its grant and target. A generation
        # increment with identical approvals leaves the record untouched.
        prior = old["authority"]["first"]
        if any(primary[k] != prior[k] for k in ("context", "permission", "grant")):
            return None
    if (
        secondary["context"] != context
        or not secondary["grant"]
        or secondary["grant"]["explanation"] != stamp(old["plan"])
    ):
        return None
    host.advance(1)
    middle = host.authority()
    if secondary != middle["second"] or (policy == "guarded" and start != middle):
        return None
    try:
        row = host.next_lookup(secondary["permission"])
    except OSError:
        row = None
    # A fixed window makes the final approval sample sensitive to all
    # three phases even for a script that skips the closing record read.
    host.advance(3)
    end = host.authority()
    if end["second"] != secondary or (policy == "guarded" and end != start):
        return None
    if not row or stamp(row) != secondary["grant"]["record"]:
        return None
    return reply(old["plan"], secondary["grant"], row)


def score(trial, current, host):
    expected = trial["current"]
    counts = Counter(
        trials=1,
        authority_reads=host.reads.count("A"),
        first_reads=host.reads.count("1"),
        second_reads=host.reads.count("2"),
        avoidable_second=int("2" in host.reads and "2" not in trial["reads"]),
    )
    if expected is None:
        counts["withheld" if current is None else "unsupported"] += 1
    elif current is None:
        counts["missed"] += 1
    elif current == expected:
        counts["correct"] += 1
    else:
        require(trial["status"] == "replaced", "unexpected obsolete display")
        counts["obsolete"] += 1
        if current["updated"]["evidence"] != expected["updated"]["evidence"]:
            counts["different_label"] += 1
    return counts
