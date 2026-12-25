"""Time a direct host template and a two-reader refusal in each runtime.

Each run measures a local pair of readers, excluding transport. Fresh
callback state, the original menu and expected outputs are set up outside
the timed regions. The paired measurement sums the three intervals for
one refusal before computing any percentiles.
"""

import json
import platform
from pathlib import Path
from subprocess import run
from time import perf_counter_ns

import premisewire as pw
from premisewire.build_refusals import _TEXT

from ..build_actions.score import latency
from ..build_explanation.cases import stamp
from ..build_reopen.__main__ import raw
from ..build_reopen.policies import Host
from ..journal.schedules import require
from .__main__ import PROPOSALS, expected_report
from .cases import FROZEN, cases
from .policies import REASONS, STATIC, Review, template

ROUNDS = 2
MESSAGES = {step: _TEXT[reason] for step, reason in REASONS.items()}


def prepare(fixtures):
    for index, item in enumerate(fixtures):
        review = Review(item, index % 6)
        review.check()
        responses = []
        for letter in PROPOSALS:
            target = review.target(letter)
            if target is None:
                continue
            packet = pw.canonical(expected_report(review, letter, target))
            responses.append(dict(letter=letter, target=target, packet=packet))
        vector = dict(
            packets=[data.decode() for data in review.args[:4]],
            views=list(review.args[4:]),
            options=review.options,
            menu=review.data.decode(),
            live=review.live,
            responses=responses,
        )
        yield review, vector


def _direct(review, letter, *args, **options):
    choice = review.order.get(letter)
    if choice is None:
        return MESSAGES["retry"]
    if choice == "read":
        return MESSAGES["stop"]
    current = pw.build_action_menu(*args, **options)
    return MESSAGES[template(current) if raw(current) == review.data else "review"]


def measure(review, response, reverse):
    letter, target = response["letter"], response["target"]
    expected = response["packet"].encode()
    elapsed = {}

    def timed(name, function, *prefix):
        host = Host(review.live)
        args = (*prefix, *review.args)
        options = dict(review.options, **host.callbacks())
        start = perf_counter_ns()
        result = function(*args, **options)
        elapsed[name] = perf_counter_ns() - start
        require(host.reads == ("" if target in STATIC else review.live["reads"]), "wrong access")
        return result

    def local():
        text = timed("local", _direct, review, letter)
        require(text == MESSAGES[target], "wrong template")

    def checked():
        report = timed("issue", pw.explain_build_refusal, review.data, letter)
        start = perf_counter_ns()
        packet = raw(report)
        elapsed["encode"] = perf_counter_ns() - start
        require(packet == expected, "wrong refusal bytes")
        text = timed("verify", pw.verify_build_refusal, packet, review.data, letter)
        require(text == MESSAGES[target], "wrong verified message")

    for method in (checked, local) if reverse else (local, checked):
        method()
    return elapsed


def summarize(rows, targets):
    groups = {"static": [], "refresh": [], "detailed": []}
    for row, target in zip(rows, targets * ROUNDS, strict=True):
        require(row.keys() == {"local", "issue", "encode", "verify"}, "missing clock")
        require(all(type(ns) is int and ns >= 0 for ns in row.values()), "invalid clock")
        row["paired"] = row["issue"] + row["encode"] + row["verify"]
        group = "static" if target in STATIC else "refresh" if target == "review" else "detailed"
        groups[group].append(row)
    return {
        group: {
            method: dict(calls=len(samples), **latency([r[method] for r in samples]))
            for method in samples[0]
        }
        for group, samples in groups.items()
        if samples
    }


def study():
    fixtures = list(cases())
    require(stamp(fixtures) == FROZEN, "unexpected refusal scenarios")
    prepared = list(prepare(fixtures))
    pairs = [(r, response) for r, v in prepared for response in v["responses"]]
    targets = [response["target"] for _, response in pairs]
    rows = []
    # One discarded warm-up. Each policy runs first once for each proposal.
    for turn in range(-1, ROUNDS):
        for index, (review, response) in enumerate(pairs):
            row = measure(review, response, (index + turn) % 2)
            if turn >= 0:
                rows.append(row)
    require(stamp(fixtures) == FROZEN, "modified inputs")
    workload = dict(vectors=[v for _, v in prepared], messages=MESSAGES, rounds=ROUNDS)
    peer = run(
        ["node", Path(__file__).with_suffix(".mjs")],
        input=raw(workload),
        capture_output=True,
        timeout=240,
    )
    require(peer.returncode == 0, peer.stderr[:1600].decode(errors="replace"))
    result = json.loads(peer.stdout)
    require(result["targets"] == targets, "different node workload")
    return dict(
        inputs=FROZEN,
        cases=len(fixtures),
        refusals_per_round=len(pairs),
        warmup_rounds=1,
        measured_rounds=ROUNDS,
        versions=dict(python=platform.python_version(), node=result["version"]),
        python=summarize(rows, targets),
        node=summarize(result["rows"], targets),
    )


if __name__ == "__main__":
    print(pw.canonical(study()))
