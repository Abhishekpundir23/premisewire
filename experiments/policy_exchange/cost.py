"""Local elapsed processing time on authorized aligned reviews. Requires Node.js."""

from statistics import median
from time import perf_counter_ns

from premisewire import canonical

from . import ARMS, _job, _node, _receive, _rules, _send
from .scenarios import decide, lookup, scenarios


def _single(desk):
    return decide(lookup(desk.feed, desk.opening), desk.version)


def measure():
    """Take separate per-call medians after warming every path, with rotated method order."""
    rules = _rules()
    trials = [t for t in scenarios() if t.scenario == "aligned"]
    kinds = (*ARMS, "digest")
    stride = 2 * (len(kinds) - 1)
    jobs = []
    samples = {kind: {"sender": [], "receiver": []} for kind in kinds}
    for i, trial in enumerate([trials[0], *trials]):
        shift = i % len(kinds)
        for kind in kinds[shift:] + kinds[:shift]:
            sent, live = trial.sent, trial.live
            if kind == "local":
                start = perf_counter_ns()
                status = _single(live)
                elapsed = perf_counter_ns() - start
                if status != live.status:
                    raise ValueError("single owner disagrees")
                if i:
                    samples[kind]["receiver"].append(elapsed)
                continue
            start = perf_counter_ns()
            body = _send(sent, kind, rules)
            sent_ns = perf_counter_ns() - start
            start = perf_counter_ns()
            status = _receive(live, kind, body, rules)
            live_ns = perf_counter_ns() - start
            if status != live.status:
                raise ValueError("unexpected answer")
            if i:
                samples[kind]["sender"].append(sent_ns)
                samples[kind]["receiver"].append(live_ns)
            jobs.extend([_job(sent, kind, rules), _job(live, kind, rules, body)])

    node = {k: {"sender": [], "receiver": []} for k in kinds if k != "local"}
    for index, (job, record) in enumerate(zip(jobs, _node(jobs, timing=True), strict=True)):
        sender = "message" not in job
        expected = (
            jobs[index + 1]["message"]
            if sender
            else trials[max(0, index // stride - 1)].live.status
        )
        result, elapsed = record
        if result != expected or type(elapsed) is not int or elapsed < 0:
            raise ValueError("invalid Node timing or response")
        if index >= stride:
            node[job["kind"]]["sender" if sender else "receiver"].append(elapsed)

    def summarize(values):
        if len(values) != len(trials):
            raise ValueError("missing measurements")
        return int(median(values))

    return dict(
        n=len(trials),
        unit="ns",
        median={
            language: {
                kind: {side: summarize(values) for side, values in each.items() if values}
                for kind, each in data.items()
            }
            for language, data in (("python", samples), ("node", node))
        },
    )


if __name__ == "__main__":
    print(canonical(measure()))
