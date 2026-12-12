"""Compare inspection policies against exhaustive replay on four small workflows."""

from collections import Counter
from functools import cache
from itertools import product

from premisewire import canonical, digest, parse, review

from .cases import CASES
from .oracle import choice, completions


@cache
def replay_table(case):
    policy, events = parse(case.source)
    rows = ((r.id, r.atom, r.text) for r in case.reports)
    return completions(policy, events, case.goal, rows)


def _possible(outcomes, known):
    return {
        status
        for labels, status in outcomes.items()
        if all(labels[i] == answer for i, answer in known.items())
    }


def _session(policy, events, case, proposed, outcomes):
    rows = case.reports
    proposal = {
        "format": "premisewire/review/1",
        "digest": digest(policy, events),
        "goal": case.goal,
        "reports": [
            {"id": r.id, "atom": r.atom, "text": r.text, **choice(p)}
            for r, p in zip(rows, proposed, strict=True)
        ],
    }
    first = review(policy, events, proposal)
    if first["proposed"] != outcomes[proposed]:
        raise RuntimeError("proposed verdict differs from event replay")

    @cache
    def query(known, held):
        if not held and not known:
            return first
        choices = {rows[i].id: choice("unresolved") for i in held}
        choices.update({rows[i].id: choice(label) for i, label in known})
        decisions = {"review_id": first["review_id"], "choices": choices}
        return review(policy, events, proposal, decisions=decisions)

    return query


def _inspect(query, rows, outcomes, truth, held, method):
    """Reveal a label only after a request. Held reports stay unresolved."""
    indices = {row.id: i for i, row in enumerate(rows)}
    known = {}
    while True:
        result = query(frozenset(known.items()), held)
        expected = _possible(outcomes, known)
        if set(result["possible"]) != expected or result["settled"] != (len(expected) == 1):
            raise RuntimeError("stopping proof differs from exhaustive replay")
        if result["settled"]:
            return set(known), result["possible"][0]
        if method in {"arrival", "newest"}:
            order = range(len(rows))
            if method == "newest":
                order = reversed(order)
            i = next((i for i in order if i not in known and i not in held), None)
        else:
            i = indices[result["next"]] if result["next"] is not None else None
        if i is None:
            return set(known), None
        if i in known or i in held:
            raise RuntimeError("requested an answered or unavailable report")
        known[i] = truth[i]


def _omission(outcomes, proposed, truth):
    """Inspect only reports whose omission changes or invalidates the initial answer."""
    inspected = set()
    for i in range(len(proposed)):
        without = (*proposed[:i], "unclear", *proposed[i + 1 :])
        if outcomes.get(without) != outcomes[proposed]:
            inspected.add(i)
    corrected = tuple(truth[i] if i in inspected else p for i, p in enumerate(proposed))
    return inspected, outcomes[corrected]


def _score(counts, inspected, answer, outcomes, proposed, truth, available):
    wrong = {i for i in available - inspected if proposed[i] != truth[i]}
    expected = outcomes[truth]
    counts["inspections"] += len(inspected)
    counts["skipped_errors"] += len(wrong)
    counts["skipped_decisive"] += sum(
        outcomes[(*truth[:i], proposed[i], *truth[i + 1 :])] != expected
        for i in wrong
        if answer is not None
    )
    counts["blocked"] += answer is None
    counts["wrong"] += answer is not None and answer != expected
    counts["false_support"] += answer == "supported" and expected != answer
    counts["missed_changes"] += answer is not None and answer != expected != outcomes[proposed]


def measure(case, hidden):
    """Vary readings independently, then hold out each writer in turn if requested."""
    policy, events = parse(case.source)
    rows = case.reports
    writers = [row.id.split(":")[0] for row in rows]
    outcomes = replay_table(case)
    truth = tuple(row.truth for row in rows)
    methods = ["all", "arrival", "newest", "next"]
    if not hidden:
        methods.extend(["omit", "trust"])
    totals = {method: Counter() for method in methods}
    stats = Counter()
    for proposed in product(*[(row.truth, row.error) for row in rows]):
        query = _session(policy, events, case, proposed, outcomes)
        for withheld in sorted(set(writers)) if hidden else [None]:
            held = frozenset(i for i, writer in enumerate(writers) if writer == withheld)
            available = set(range(len(rows))) - held
            full = _possible(outcomes, {i: truth[i] for i in available})
            reference = outcomes[truth] if len(full) == 1 else None
            stats["cases"] += 1
            stats["unavailable"] += len(held)
            stats["changed"] += outcomes[proposed] != outcomes[truth]
            for method in methods:
                if method == "all":
                    inspected, answer = available, reference
                elif method == "trust":
                    inspected, answer = set(), outcomes[proposed]
                elif method == "omit":
                    inspected, answer = _omission(outcomes, proposed, truth)
                else:
                    inspected, answer = _inspect(query, rows, outcomes, truth, held, method)
                    if answer != reference:
                        raise RuntimeError("inspection strategy disagrees with full review")
                _score(totals[method], inspected, answer, outcomes, proposed, truth, available)
    return {"name": policy.name, "verdict": outcomes[truth], "methods": totals, **stats}


def sensitivity(case):
    """Measure order effects across every valid reading of the same report slots."""
    policy, events = parse(case.source)
    rows = case.reports
    outcomes = replay_table(case)
    query = _session(policy, events, case, ("unclear",) * len(rows), outcomes)
    counts = Counter(all=len(rows) * len(outcomes))
    for truth, expected in outcomes.items():
        for method in ("arrival", "newest", "next"):
            inspected, answer = _inspect(query, rows, outcomes, truth, frozenset(), method)
            if answer != expected:
                raise RuntimeError("wrong verdict on a legal reading")
            counts[method] += len(inspected)
    return {"name": policy.name, "cases": len(outcomes), "inspections": counts}


def benchmark():
    results = {}
    for group, hidden in (("available", False), ("one_writer_unavailable", True)):
        workflows = [measure(case, hidden) for case in CASES]
        totals = {method: Counter() for method in workflows[0]["methods"]}
        for row in workflows:
            for method, counts in row["methods"].items():
                totals[method].update(counts)
        summary = {k: sum(w[k] for w in workflows) for k in ("cases", "unavailable", "changed")}
        results[group] = {"workflows": workflows, "methods": totals, **summary}
    workflows = [sensitivity(case) for case in CASES]
    results["sensitivity"] = {
        "workflows": workflows,
        "cases": sum(w["cases"] for w in workflows),
        "inspections": sum((w["inspections"] for w in workflows), Counter()),
    }
    return results


if __name__ == "__main__":
    print(canonical(benchmark()))
