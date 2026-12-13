"""Render checked decisions beside simulated agent proposals in an offline page."""

from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import AcceptanceLog, ReplyInbox, canonical, issue_reply, present_acceptance

_ROOT = Path(__file__).parent
_ROUTE = {"authority": "builds", "destination": "desk"}


def _accept(box, log, review, revision):
    key = review["request"]
    box.register(**review, authority=_ROUTE["authority"], archive=_ROUTE["destination"])
    record = box.deliver(issue_reply(**review), request=key)["acceptance"]
    trusted = dict(**review, **_ROUTE, revision=revision, accepted=review["reviewed"])
    saved = log.record(canonical(record), **trusted)
    box.confirm(saved["ack"], request=key)
    return canonical(log.get(key, **_ROUTE)), trusted


def _view(source, head):
    return {
        "latest": source,
        "latest_revision": head["revision"],
        "latest_unavailable": head["unavailable"],
        "expected_latest": head["snapshot"],
    }


def _compare(accepted, view, previous, baseline_revision):
    wire, trusted = accepted
    brief = present_acceptance(wire, **trusted, **view)
    claim = brief["claim"]
    then = brief["assessment"]["at_acceptance"]
    proposals = {
        "absent": None,
        "copy": claim,
        "decision": claim | {"decision": "reject" if claim["decision"] == "rely" else "rely"},
        "time": claim
        | {"time": "at_acceptance", "decision": then["decision"], "revision": then["revision"]},
        "revision": claim | {"revision": baseline_revision},
        "citation": {key: value for key, value in claim.items() if key != "citation"},
        "request": claim | {"request": "another-review"},
        "abstain": claim | {"decision": "abstain"},
        "reuse": previous,
    }
    comparisons = {}
    for name, proposal in proposals.items():
        result = present_acceptance(wire, proposal=proposal, **trusted, **view)
        comparison = result.pop("comparison")
        if result != {key: value for key, value in brief.items() if key != "comparison"}:
            raise ValueError("a proposal changed the checked report")
        comparisons[name] = {"proposal": proposal, "comparison": comparison}
    return {"brief": brief, "comparisons": comparisons}


def records():
    """Generate every comparison locally from a single ordered publication history."""
    before, reviewed, latest = (
        (_ROOT / "network" / f"{name}.pwn").read_text(encoding="utf-8")
        for name in ("before", "after", "latest")
    )
    with TemporaryDirectory() as directory:
        box = ReplyInbox(Path(directory) / "authority.sqlite")
        log = AcceptanceLog(Path(directory) / "desk.sqlite")
        baseline = box.publish(before, expected_revision=0)
        head = box.publish(reviewed, expected_revision=baseline["revision"])
        views = {"review": _view(reviewed, head)}
        accepted = {}
        for node in ("qa", "release", "support"):
            review = dict(before=before, reviewed=reviewed, node=node, request=f"{node}-29")
            accepted[node] = _accept(box, log, review, head["revision"])
        for name, missing in (("passed", ()), ("missing", ("build",)), ("restored", ())):
            head = box.publish(latest, expected_revision=head["revision"], unavailable=missing)
            views[name] = _view(latest, head)
        views["offline"] = {"latest": None, "latest_revision": None}

        # Reuse the first checked claim for this publication or a previous one.
        # Restoring availability reproduces the build 30 snapshot at a later revision.
        results = {}
        for node, acceptance in accepted.items():
            cases = {}
            for name, view in views.items():
                prior = "review" if name in ("review", "passed") else "passed"
                wire, trusted = acceptance
                previous = present_acceptance(wire, **trusted, **views[prior])["claim"]
                cases[name] = _compare(acceptance, view, previous, baseline["revision"])
            results[node] = cases
        return results


def render():
    template = (_ROOT / "brief_demo.html").read_text(encoding="utf-8")
    return template.replace("__BRIEFS__", canonical(records()).replace("<", "\\u003c"))


if __name__ == "__main__":
    print(render())
