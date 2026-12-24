"""Measure local evidence checks separately from inference and input preparation."""

from time import perf_counter_ns

import premisewire as pw

from ..build_explanation.cases import stamp
from ..build_reopen.__main__ import inputs, raw
from ..build_reopen.policies import Host
from ..journal.schedules import require
from .cases import FROZEN, cases
from .score import latency


def _call(times, sample, rotation, fn, *args):
    c, trial = sample["case"], sample["trial"]
    host = Host(trial)
    opts = dict(rotation=rotation, expected=c["host"], bookmark=c["bookmark"], **host.callbacks())
    start = perf_counter_ns()
    output = fn(*args, **opts)
    times.append(perf_counter_ns() - start)
    require(host.reads == trial["reads"], "unexpected reads")
    return output


def measure(fixtures):
    result = {"menu": [], "recommend": []}
    for sample in fixtures:
        args = inputs(sample["case"])
        for rotation in range(6):
            menu = _call(result["menu"], sample, rotation, pw.build_action_menu, *args)
            decision = _call(
                result["recommend"], sample, rotation, pw.recommend_build_action, raw(menu), *args
            )
            require(decision["action"] == sample["gold"], "wrong recommendation")
    return result


def study():
    fixtures = list(cases())
    require(stamp(fixtures) == FROZEN, "unexpected cases")
    measure(fixtures[:1])
    rounds = [measure(fixtures) for _ in range(3)]
    result = {}
    for key in rounds[0]:
        times = [ns for row in rounds for ns in row[key]]
        result[key] = dict(calls=len(times), **latency(times))
    return result


if __name__ == "__main__":
    print(pw.canonical(study()))
