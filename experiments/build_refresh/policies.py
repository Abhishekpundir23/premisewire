"""Simulate a fixed window of time, independently of which callbacks a method uses."""

from collections import Counter
from copy import deepcopy

from ..build_answer.records import read_local
from ..build_explanation.cases import stamp
from ..journal.schedules import require


class Host:
    """Authority is a mutable host object. A live lookup may change it in place."""

    def __init__(self, trial):
        self.trial = trial
        self.state = deepcopy(trial["opening"])
        self.counts = Counter(authority_reads=0, archive_reads=0)

    def close(self):
        self.state.update(deepcopy(self.trial["closing"]))

    def authority(self):
        self.counts["authority_reads"] += 1
        if self.counts["authority_reads"] > 1:
            self.close()
        return self.state

    def lookup(self, permission):
        self.counts["archive_reads"] += 1
        self.close()
        if self.trial["target"] != permission["target"]:
            raise OSError("missing or different journal")
        return deepcopy(self.trial["row"])


def local(policy, report, old, host):
    """Minimal scripts under the study's trusted inputs, without a packet reader."""
    if policy == "cache":
        return old["answer"]
    auth = deepcopy(host.authority())
    result = None
    if policy == "checked_cache":
        if auth == old["authority"]:
            result = old["answer"]
    elif auth["grant"] is not None and auth["context"] == report["context"]:
        grant = auth["grant"]
        try:
            row = host.lookup(auth["permission"])
        except OSError:
            row = None
        if row and stamp(row) == grant["record"]:
            relation = read_local(row["first"])
            updated = report["exact"].copy()
            if relation is not None:
                updated.update(report["outcomes"][relation])
            result = dict(old["answer"], grant=stamp(grant), answer=relation, updated=updated)
    if policy != "one_check" and host.authority() != auth:
        return None
    return result


def score(trial, current, host):
    expected = trial["current"]
    counts = host.counts.copy()
    counts["trials"] = 1
    if expected is None:
        counts["withheld" if current is None else "unsupported"] += 1
    elif current is None:
        counts["missed"] += 1
    elif current == expected:
        counts["correct"] += 1
    else:
        require(trial["status"] == "replaced", "unexpected mismatch")
        counts["obsolete"] += 1
        if current["updated"]["evidence"] != expected["updated"]["evidence"]:
            counts["different_label"] += 1
    return counts
