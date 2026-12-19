"""Per-request local cost on static, authorized histories. Run as a module."""

import tracemalloc
from statistics import median
from time import perf_counter_ns

from premisewire import canonical
from premisewire.interval_policy import interval_decision
from premisewire.policy_queue import decide_queue

from ..interval.corpus import cases
from .fixtures import direct, request

SHAPES = tuple((n, p) for n in (1, 4, 16, 32) for p in (1, 4, 8) if p <= n)
_SCENARIOS = ("steady1", "recovered1", "unresolved", "failed")
_REPEATS = 3


def full(case, authority, files):
    """Run the complete single-question API for every authorized question."""
    if authority["grant"] != "both" or case.grant != "both":
        return {"action": "deny"}
    answers = []
    common = None
    for question in authority["questions"]:
        row = interval_decision(
            case.feed,
            files[question["policy"]],
            case_id=authority["case"],
            expected=authority["expected"],
            opening=authority["opening"],
            grant=authority["grant"],
            policy_digest=question["policy"],
            goal=question["goal"],
        )
        answers.append({key: row.pop(key) for key in ("policy", "goal", "status", "fired")})
        if common is not None and common != row:
            raise ValueError("different history inside queue")
        common = row
    return dict(**common, epoch=authority["epoch"], reviewer=authority["reviewer"], answers=answers)


def _queue(case, authority, files):
    return decide_queue(lambda: authority, lambda: case.feed, files.__getitem__)


_METHODS = {"direct": direct, "full": full, "queue": _queue}


def _sample(method, args, expected, metric):
    if metric == "ns":
        start = perf_counter_ns()
        result = method(*args)
        value = perf_counter_ns() - start
    else:
        tracemalloc.start()
        try:
            result = method(*args)
            _, value = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
    if result != expected:
        raise ValueError("queue decision differs from trusted job lookup")
    return value


def _row(histories, n, policies):
    # Only synthetic storage contents and reference outputs pre-exist. Each call
    # includes reader setup, job lookup, rule processing and the completed output.
    trials = []
    for case in histories:
        args = (case, *request(case, n, policies))
        expected = direct(*args)
        if any(expected[key] != value for key, value in case.truth.items()):
            raise ValueError("lookup disagrees with raw history labels")
        trials.append((args, expected))
    for method in _METHODS.values():
        _sample(method, *trials[0], "ns")  # warm each reader once

    row = dict(n=n, policies=policies)
    order = tuple(_METHODS)
    for metric in ("ns", "peak_bytes"):
        samples = {key: [] for key in order}
        for i, (args, expected) in enumerate(trials * _REPEATS):
            shift = i % len(order)
            for key in order[shift:] + order[:shift]:
                samples[key].append(_sample(_METHODS[key], args, expected, metric))
        for key, values in samples.items():
            row.setdefault(key, {})[metric] = int(median(values))
    return row


def validate(result):
    """Reject partial, reordered or non-integral cost reports before display."""
    if (
        type(result) is not dict
        or result.keys() != {"rows", "repeats", "samples"}
        or type(result["repeats"]) is not int
        or result["repeats"] != _REPEATS
        or type(result["samples"]) is not int
        or result["samples"] != len(_SCENARIOS) * _REPEATS
        or type(result["rows"]) is not list
        or len(result["rows"]) != len(SHAPES)
    ):
        raise ValueError("expected a complete queue benchmark")
    for row, shape in zip(result["rows"], SHAPES, strict=True):
        if (
            type(row) is not dict
            or row.keys() != {"n", "policies", *_METHODS}
            or type(row["n"]) is not int
            or type(row["policies"]) is not int
            or (row["n"], row["policies"]) != shape
        ):
            raise ValueError("unexpected queue dimensions")
        for key in _METHODS:
            metrics = row[key]
            if (
                type(metrics) is not dict
                or metrics.keys() != {"ns", "peak_bytes"}
                or any(type(v) is not int or not 0 < v < 2**53 for v in metrics.values())
            ):
                raise ValueError("expected positive queue measurements")


def measure():
    """Measure median latency and peak Python allocations in separate passes."""
    if tracemalloc.is_tracing():
        raise RuntimeError("run queue measurements without an existing trace")
    histories = [
        case
        for case in cases()
        if case.split == "test" and case.block == 1 and case.scenario in _SCENARIOS
    ]
    if tuple(case.scenario for case in histories) != _SCENARIOS or any(
        case.grant != "both" for case in histories
    ):
        raise ValueError("missing authorized cost histories")
    result = dict(
        repeats=_REPEATS,
        samples=len(histories) * _REPEATS,
        rows=[_row(histories, n, policies) for n, policies in SHAPES],
    )
    validate(result)
    return result


if __name__ == "__main__":
    print(canonical(measure()))
