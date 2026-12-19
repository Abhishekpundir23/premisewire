"""Compare Rego, Wire and a check across the two engines on the same handoffs."""

from copy import deepcopy
from statistics import median
from threading import Lock
from time import perf_counter_ns

from integrations.opa.adapter import LocalOPA
from premisewire import WireError, canonical
from premisewire.policy_queue import offer_queue, verify_queue
from premisewire.review_contract import offer_contract, verify_contract

from .application import application
from .scenarios import files, fixture, plans, statuses

METHODS = ("app", "queue", "contract")
_MISMATCH = {
    key: f"{name} delivery differs"
    for key, name in zip(METHODS, ("application", "queue", "contract"), strict=True)
}


def _host(method, record):
    host = deepcopy(record)
    if method != "contract":
        pair = host.pop("contract")
        if method == "app":
            host.update(rego=pair["rego"], goals=pair["goals"])
        else:
            host["questions"] = [dict(policy=pair["wire"], goal=g) for g in pair["goals"]]
    return host


class Slot:
    """One process. The host serializes publication of authority and use of a result."""

    def __init__(self, approval):
        self.lock = Lock()
        self.live = deepcopy(approval)
        self.used = []

    def publish(self, approval):
        with self.lock:
            self.live = deepcopy(approval)

    def read(self):
        with self.lock:
            return deepcopy(self.live)

    def use(self, approval, answers):
        with self.lock:
            if self.live != approval or self.live["grant"] != "both":
                return False
            self.used.append(tuple(answers))
            return True


class Endpoint:
    """Host callbacks. Scenario labels only schedule events, never decide a status."""

    def __init__(self, slot, feed, store, event=None):
        self.slot = slot
        self.feed = feed
        self.store = store
        self.event = event
        self.checks = 0
        self.calls = 0

    def authority(self):
        self.checks += 1
        if self.checks == self.event:
            self.slot.publish({"grant": "none"})
        return self.slot.read()

    def load(self):
        if self.feed is None:
            raise FileNotFoundError("history unavailable")
        return self.feed

    def policy(self, pin):
        self.calls += 1
        return self.store[pin]

    def args(self):
        return self.authority, self.load, self.policy


def _exchange(method, sender, receiver, rego):
    if method == "app":
        stamp = application(*sender.args(), rego)
    elif method == "queue":
        stamp = offer_queue(*sender.args())
    else:
        stamp = offer_contract(*sender.args())
    if type(stamp) is not bytes or len(stamp) != 32:
        raise ValueError("expected a complete sender receipt")
    try:
        if method == "app":
            result = application(*receiver.args(), rego, proposed=stamp)
        elif method == "queue":
            result = verify_queue(stamp, *receiver.args())
        else:
            result = verify_contract(stamp, *receiver.args(), rego=rego)
    except FileNotFoundError:
        if receiver.feed is not None:
            raise
        result = {"action": "missing"}
    except WireError as exc:
        if str(exc) != _MISMATCH[method]:
            raise
        result = {"action": "reject"}
    return len(stamp), result


def _outcome(scenario, method):
    if scenario == "aligned" or (scenario == "split" and method != "contract"):
        return "checked"
    if scenario in ("withdraw", "at_use"):
        return "deny"
    if scenario == "missing":
        return "missing"
    return "reject"


def _expected(trial):
    return dict(
        scenario=trial.scenario,
        version=trial.version,
        outcomes={k: _outcome(trial.scenario, k) for k in METHODS},
        answers=trial.expected if trial.scenario == "aligned" else [],
    )


def _exercise(trial, method, store, rego, accepted, counts, times):
    race = trial.scenario
    sent = _host(method, trial.sent)
    live = _host(method, trial.live)
    event = None
    if race == "withdraw":
        event = 3 if method == "queue" else 4
    key = (method, live["case"], live["expected"])
    if race == "late":
        slot = accepted[key]
        if slot.read() != live or len(slot.used) != 1:
            raise ValueError("expected an already accepted v2 delivery")
    else:
        slot = Slot(live)
    sender = Endpoint(Slot(sent), trial.before, store)
    receiver = Endpoint(slot, None if race == "missing" else trial.after, store, event)
    start = perf_counter_ns()
    size, result = _exchange(method, sender, receiver, rego)
    elapsed = perf_counter_ns() - start
    if race == "aligned":
        times.append(elapsed)
    counts["bytes"] += size
    counts["calls"] += sender.calls + receiver.calls
    if sender.calls != 1 or receiver.calls != int(race != "missing"):
        raise ValueError("unexpected work at a policy endpoint")
    outcome = result["action"]
    if outcome == "checked":
        answers = [a["status"] for a in result["answers"]]
        expected = trial.expected
        if race == "split" and method == "queue":
            expected = statuses(dict(current="yes", continuous="yes", citation="no"), "v1")
        if answers != expected:
            raise ValueError("decision differs from raw job labels")
        if race == "at_use":
            slot.publish({"grant": "none"})
        stale = race not in ("aligned", "split")
        counts["stale_without_guard"] += int(stale)
        if slot.use(live, answers):
            counts["stale"] += int(stale)
            if race == "aligned" and trial.version == "v2":
                accepted[key] = slot
        else:
            outcome = "deny"
    elif result != {"action": outcome}:
        raise ValueError("withheld outcome carried a result")
    counts["false_holds"] += int(race == "aligned" and outcome != "checked")
    if race == "late" and len(slot.used) != 1:
        raise ValueError("delayed delivery changed the new decision")
    return outcome


def study(opa=None):
    """Use a table by default. A supplied local executable enables the actual OPA run."""
    engine = "fixture" if opa is None else "opa"
    rego = fixture if opa is None else LocalOPA(opa)
    methods = {
        k: dict(bytes=0, median_ns=None, calls=0, stale_without_guard=0, stale=0, false_holds=0)
        for k in METHODS
    }
    times = {k: [] for k in METHODS}
    store = files()
    accepted = {}
    rows = []
    for i, trial in enumerate(plans()):
        row = _expected(trial)
        shift = i % len(METHODS)
        observed = {
            k: _exercise(trial, k, store, rego, accepted, methods[k], times[k])
            for k in METHODS[shift:] + METHODS[:shift]
        }
        if observed != row["outcomes"]:
            raise ValueError(f"unexpected result in {trial.scenario}")
        rows.append(row)
    if opa is not None:
        for k, values in times.items():
            methods[k]["median_ns"] = int(median(values))
    report = dict(
        engine=engine, histories=len(accepted) // len(METHODS), methods=methods, rows=rows
    )
    validate(report)
    return report


def validate(report):
    """Verify replay shape and labels before rendering an externally timed run."""
    if (
        type(report) is not dict
        or report.keys() != {"engine", "histories", "methods", "rows"}
        or report["engine"] not in ("fixture", "opa")
        or report["histories"] != 72
    ):
        raise ValueError("unexpected contract report")
    rows = report["rows"]
    if type(rows) is not list or len(rows) != 192 or rows != [_expected(t) for t in plans()]:
        raise ValueError("unexpected contract trials")
    methods = report["methods"]
    if type(methods) is not dict or methods.keys() != set(METHODS):
        raise ValueError("unexpected contract methods")
    for counts in methods.values():
        if type(counts) is not dict:
            raise ValueError("invalid contract metrics")
        ns = counts.get("median_ns")
        if report["engine"] == "fixture":
            if ns is not None:
                raise ValueError("unexpected fixture timing")
        elif type(ns) is not int or not 1 <= ns <= 2**53 - 1:
            raise ValueError("invalid contract timing")
        expected = dict(
            bytes=6144, calls=378, stale_without_guard=6, stale=0, false_holds=0, median_ns=ns
        )
        if canonical(counts) != canonical(expected):
            raise ValueError("unexpected contract metrics")
