"""Compare policy guidance and replay the exact Python reports in Node.js."""

import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from subprocess import run

import premisewire as pw

from ..build_actions.__main__ import LETTERS, renew
from ..build_explanation.cases import stamp
from ..build_reopen.__main__ import raw
from ..journal.schedules import require
from .cases import FROZEN, cases
from .policies import REASONS, STATIC, Review

PROPOSALS = (*LETTERS, "A keep")
BASELINES = ("generic", "fixed", "cached", "local")


def expected_report(review, letter, target):
    report = {"format": "premisewire/build-refusal/1", "reason": REASONS[target], "next": target}
    if target not in STATIC and target != "review":
        report["binding"] = stamp(dict(menu=stamp(review.menu), proposal=letter))
    return report


def score(target, candidate, withdrawn):
    specific = candidate in ("keep", "replace", "first", "plan") and target == "review"
    return dict(
        total=1,
        exact=candidate == target,
        review=candidate == "review",
        avoidable=candidate == "review" and target != "review",
        unsupported=specific,
        after_withdrawal=specific and withdrawn,
    )


def exercise(review, totals, policies, variants, digest):
    review.check()
    case = review.item["case"]
    revoked = next(t for t in case["trials"] if t["name"] == "withdraw-first")
    renewed = renew(review.live)
    withdrawn = review.live["name"].startswith("withdraw-")
    responses = []
    for letter in PROPOSALS:
        target = review.target(letter)
        static = target in STATIC
        proposal = review.data, letter
        report = review.call(
            pw.explain_build_refusal, *proposal, static=static, reject=target is None
        )
        if target is None:
            totals.update(supported=1)
            responses.append(dict(letter=letter))
            continue
        require(report == expected_report(review, letter, target), "wrong explanation")
        packet = raw(report)
        text = review.call(pw.verify_build_refusal, packet, *proposal, static=static)
        variants[target].add((packet, text))
        digest.update(packet + b"\n" + text.encode() + b"\n")
        totals.update(
            refusals=1,
            packet_bytes=len(packet),
            text_bytes=len(text.encode()),
            static=static,
            withdrawn_reviews=withdrawn and target == "review",
        )
        candidates = {k: review.baseline(k, letter) for k in BASELINES}
        for method, value in dict(candidates, verified=report["next"]).items():
            policies[method].update(score(target, value, withdrawn))
        other = None
        if "binding" in report:
            # Change only the submitted letter. Keep it wrong for the same reason.
            other = next(k for k in LETTERS if k != letter and review.target(k) == target)
            review.call(pw.verify_build_refusal, packet, review.data, other, reject=True)
            for trial in (renewed, revoked):
                review.call(pw.verify_build_refusal, packet, *proposal, trial=trial, reject=True)
            totals.update(renewed_rejected=1, withdrawn_rejected=1, swapped_rejected=1)
        responses.append(dict(letter=letter, packet=packet.decode(), text=text, other=other))
    # Send only the inputs needed to reconstruct the review and validate each byte.
    return dict(
        case={k: case[k] for k in ("old", "report", "series", "host", "bookmark")},
        shown=review.item["shown"],
        live=review.live,
        revoked=revoked,
        renewed=renewed,
        rotation=review.rotation,
        menu=review.data.decode(),
        responses=responses,
    )


def crosscheck(fixtures):
    totals = Counter(cases=len(fixtures))
    variants, policies = defaultdict(set), defaultdict(Counter)
    digest = sha256()
    vectors = [
        exercise(Review(item, i % 6), totals, policies, variants, digest)
        for i, item in enumerate(fixtures)
    ]
    for target in (*STATIC, "review"):
        require(len(variants[target]) <= 1, "nonconstant public guidance")
    peer = run(
        ["node", Path(__file__).with_name("peer.mjs")],
        input=raw(vectors),
        capture_output=True,
        timeout=240,
    )
    require(peer.returncode == 0, peer.stderr[:1600].decode(errors="replace"))
    require(json.loads(peer.stdout) == dict(totals, digest=digest.hexdigest()), "peer mismatch")
    return dict(
        totals,
        digest=digest.hexdigest(),
        policies=policies,
        variants={k: len(v) for k, v in variants.items()},
    )


def study():
    fixtures = list(cases())
    require(stamp(fixtures) == FROZEN, "unexpected refusal scenarios")
    summary = crosscheck(fixtures)
    require(stamp(fixtures) == FROZEN, "modified inputs")
    return dict(summary, inputs=FROZEN)


if __name__ == "__main__":
    print(pw.canonical(study()))
