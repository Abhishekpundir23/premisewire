"""Two offline consumers of identical report predictions.

The host supplies a validated policy and report metadata. Only a predicted
withdrawal uses the host-supplied reference. Unclear reports and abstentions
produce no assertion. Invalid predictions (including a withdrawal of a skipped
report) take precedence over an abstention anywhere in the case.
"""

from collections import Counter, defaultdict

from premisewire import Policy, WireError, evaluate, load_packet, make_event, pack

_LABELS = ("yes", "no", "unclear", "withdraw", "abstain")


def _valid(policy, reports, labels, goal):
    if len(labels) != len(reports) or any(label not in _LABELS for label in labels):
        return False
    if not any(goal in names for names in policy.sources.values()) and not any(
        r.head.removeprefix("!") == goal for r in policy.rules
    ):
        return False
    counts = Counter()
    for row, label in zip(reports, labels, strict=True):
        writer = row["id"].partition(":")[0]
        counts[writer] += 1  # Count all reports, even a skipped one.
        allowed = policy.sources.get(writer, ())
        if row["id"] != f"{writer}:{counts[writer]}" or row["atom"] not in allowed:
            return False
        if label == "withdraw" and not isinstance(row.get("ref"), str):
            return False
    return True


def conventional(policy: Policy, reports: list[dict], labels: list[str], goal: str) -> str:
    """Dictionary of active reports and a recursive rule evaluator, independent of PW."""
    if not _valid(policy, reports, labels, goal):
        return "invalid"
    active = {}
    for row, label in zip(reports, labels, strict=True):
        rid, atom = row["id"], row["atom"]
        if label in ("yes", "no"):
            active[rid] = atom if label == "yes" else "!" + atom
        elif label == "withdraw":
            ref = row["ref"]
            if (
                ref not in active
                or ref.partition(":")[0] != rid.partition(":")[0]
                or active[ref].removeprefix("!") != atom
            ):
                return "invalid"
            del active[ref]
    if "abstain" in labels:
        return "abstain"

    rules = defaultdict(list)
    for rule in policy.rules:
        rules[rule.head.removeprefix("!")].append(rule)
    facts = {name: set() for names in policy.sources.values() for name in names}
    for literal in active.values():
        facts[literal.removeprefix("!")].add(literal)

    def support(name):
        if name not in facts:
            # An input or derived condition must have exactly the requested
            # sign to fire a rule. A dispute blocks both signs downstream.
            facts[name] = {
                r.head
                for r in rules[name]
                if all(support(lit.removeprefix("!")) == {lit} for lit in r.body)
            }
        return facts[name]

    signs = support(goal)
    if not signs:
        return "unknown"
    if len(signs) == 2:
        return "conflict"
    return "supported" if goal in signs else "refuted"


def replay(policy: Policy, reports: list[dict], labels: list[str], goal: str) -> str:
    """Compile predictions into writer streams and evaluate a new binary receiver."""
    if not _valid(policy, reports, labels, goal):
        return "invalid"
    streams = defaultdict(list)
    assertions = {}
    for row, label in zip(reports, labels, strict=True):
        if label in ("unclear", "abstain"):
            continue
        writer = row["id"].partition(":")[0]
        if label == "withdraw":
            # Report IDs and event IDs can diverge after a skipped report.
            target = assertions.get(row["ref"])
            if target is None or target.value.removeprefix("!") != row["atom"]:
                return "invalid"
            kind, value = "retract", target.id
        else:
            kind, value = "assert", ("!" if label == "no" else "") + row["atom"]
        try:
            event = make_event(policy, streams[writer], writer, kind, value, row["text"])
        except WireError:  # Includes a different owner or a second withdrawal.
            return "invalid"
        streams[writer].append(event)
        if kind == "assert":
            assertions[row["id"]] = event

    if "abstain" in labels:
        return "abstain"
    received = ()
    for writer, stream in streams.items():
        received = load_packet(policy, received, pack(policy, stream), writers=[writer])
    return evaluate(policy, received, goal)["status"]
