"""Retrospective review of frozen model predictions. No inference or network access."""

from collections import Counter

from experiments.transfer.score import score
from experiments.transfer.study import MODELS, ORDERS, ROOT, schedule
from premisewire import canonical, digest, review
from premisewire.protocol import decode

_METHODS = ("all", "source", "newest", "next", "check_targets")


def _reading(report, label):
    ref = report["ref"] if label == "withdraw" else None
    return {
        "reading": "unresolved" if label == "abstain" else label,
        "ref": "report:" + ref if ref else None,
    }


def _inspect(method, query, order):
    """Inspect only selected reports. Decisions never consult draft accuracy."""
    if method == "all":
        return query(order)
    seen = set()
    while True:
        result = query(seen)
        if not result["settled"]:
            if method in ("source", "newest"):
                candidates = order if method == "source" else reversed(order)
                rid = next(r for r in candidates if r not in seen)
            else:
                rid = result["next"]
        elif method == "check_targets" and result["requires_assertion"]:
            rid = result["requires_assertion"][0]
        else:
            return result
        if rid not in result["pending"]:
            raise RuntimeError("invalid inspection request")
        seen.add(rid)


def _measure(trial, row, totals):
    proposal = {
        "format": "premisewire/review/1",
        "digest": digest(trial.policy, ()),
        "goal": trial.goal,
        "reports": [
            report | _reading(report, label)
            for report, label in zip(trial.reports, row["labels"], strict=True)
        ],
    }
    first = review(trial.policy, (), proposal)
    initial = row["replay"]
    status = None if initial in ("invalid", "abstain") else initial
    # The frozen checker dropped abstentions. A withdrawal targeting one
    # was invalid there, but can become valid after review resolves the target.
    deferred = {"report:" + r["id"] for r in proposal["reports"] if r["reading"] == "unresolved"}
    broken = bool(first["proposed_issues"]) or any(
        r["ref"] in deferred for r in proposal["reports"]
    )
    if (
        trial.name != row["case"]
        or initial != row["conventional"]
        or first["proposed"] != status
        or broken != (initial == "invalid")
        or (not broken and bool(deferred)) != (initial == "abstain")
    ):
        raise RuntimeError(f"archive replay mismatch for {trial.name}")
    index = {r["id"]: i for i, r in enumerate(trial.reports)}
    memo = {frozenset(): first}

    def query(requested):
        key = frozenset(requested)
        if key not in memo:
            choices = {
                rid: _reading(trial.reports[index[rid]], trial.labels[index[rid]])
                for rid in requested
            }
            decisions = {"review_id": first["review_id"], "choices": choices}
            memo[key] = review(trial.policy, (), proposal, decisions=decisions)
        return memo[key]

    results = {name: _inspect(name, query, list(index)) for name in _METHODS}
    expected = trial.expected
    wrong = {rid for rid, i in index.items() if row["labels"][i] != trial.labels[i]}
    counts = totals["drafts"]
    counts["cases"] += 1
    counts["errors"] += len(wrong)
    counts["invalid"] += initial == "invalid"
    counts["invalid_held"] += broken and not first["proposed_issues"]
    counts["abstain"] += initial == "abstain"
    changed = status is not None and status != expected
    counts["wrong_verdicts"] += changed
    if initial == "supported" and changed:
        # Separate diagnostic, with access to the answer key after review.
        corrected = [query({rid})["preview"] for rid in wrong]
        counts["false_support"] += 1
        counts["survives_every_single_fix"] += all(x == "supported" for x in corrected)
        counts["no_single_fix_matches"] += expected not in corrected

    for name, result in results.items():
        pending = set(result["pending"])
        skipped = len(pending & wrong)
        counts = totals[name]
        counts["inspections"] += len(index) - len(pending)
        counts["unchecked_targets"] += len(result["requires_assertion"])
        counts["skipped_errors"] += skipped
        counts["skipped_invalid"] += skipped if initial == "invalid" else 0
        counts["skipped_abstain"] += skipped if initial == "abstain" else 0
        counts["incomplete_previews"] += result["preview"] is None
        counts["missed_changes"] += changed and result["possible"] != [expected]
        if (
            not result["settled"]
            or result["possible"] != [expected]
            or result["preview"] not in (expected, None)
        ):
            raise RuntimeError(f"review disagrees with full replay on {trial.name} using {name}")


def benchmark():
    trials = schedule("primary")[1]
    result = {}
    overall = {name: Counter() for name in ("drafts", *_METHODS)}
    for size, model in MODELS.items():
        archive = decode((ROOT / f"results-{size}.json").read_bytes())
        if archive["model"] != model:
            raise ValueError("unexpected model archive")
        cases = score(archive)["cases"]
        for order in ORDERS:
            totals = {name: Counter() for name in overall}
            for trial, case in zip(trials, cases, strict=True):
                _measure(trial, case[order], totals)
            result[f"{size} {order}"] = totals
            for name in overall:
                overall[name].update(totals[name])
    result["total"] = overall
    return result


if __name__ == "__main__":
    print(canonical(benchmark()))
