"""Score one proposal per request, then measure errors before and after confirmation."""

import argparse
from collections import Counter, defaultdict
from functools import cache
from itertools import product
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.intent import QUESTIONS, select_scope
from premisewire.scope import scope_request
from premisewire.scope_confirm import resolve_confirmed_scope

from ..scope.reader import read_scope
from ..scope.score import FIELDS, GRANTS, _costs, _host_matrix, load
from ..scope.study import LABELS, MODELS, PACKAGES, SPLITS, pairs
from .study import BUDGET, fingerprint, questions, schedule

METHODS = ("menu", "fields", "rule")


def _decode(archive):
    if (
        not isinstance(archive, dict)
        or set(archive) != {"study", "model", "packages", "predictions"}
        or archive["study"] != fingerprint()
        or archive["model"] not in MODELS.values()
        or archive["packages"] != PACKAGES
    ):
        raise ValueError("wrong study, model or packages")
    rows = archive["predictions"]
    tasks = schedule()
    if not isinstance(rows, list) or len(rows) != len(tasks):
        raise ValueError("expected one prediction per task")
    slots = defaultdict(dict)
    tokens = Counter()
    for t, row in zip(tasks, rows, strict=True):
        if not isinstance(row, list) or len(row) != 3 or row[0] != t.key:
            raise ValueError("prediction differs from the scheduled prompt")
        _, scores, n = row
        if (
            not isinstance(scores, list)
            or len(scores) != len(t.options)
            or any(type(x) is not int or abs(x) >= 2**53 for x in scores)
            or type(n) is not int
            or not 0 < n <= len(t.text.encode())
        ):
            raise ValueError("invalid logits or token count")
        group = (t.question.key, "menu" if t.arm == "menu" else "fields")
        tokens[group] += n
        if tokens[group] > BUDGET:
            raise ValueError("input token budget exceeded")
        slot = (t.arm, t.order)
        target = slots[t.question.key]
        if slot in target:
            raise ValueError("duplicate slot")
        target[slot] = dict(zip(t.options, scores, strict=True))
    return slots, tokens


def winner(votes, fallback):
    """Sum by meaning across all assignments of that meaning to answer letters."""
    totals = Counter()
    for vote in votes:
        totals.update(vote)
    high = max(totals.values())
    best = [k for k, v in totals.items() if v == high]
    return best[0] if len(best) == 1 else fallback


def _row(q, slots, tokens):
    menu = [slots["menu", i] for i in range(4)]
    binary = {k: [slots[k, i] for i in range(2)] for k in QUESTIONS}
    bits = {k: winner(v, "unsure") for k, v in binary.items()}
    # The eight mappings are diagnostics. They reuse the same six model calls.
    raw = {k: [winner([v], "unsure") for v in votes] for k, votes in binary.items()}
    assignments = [
        select_scope(dict(zip(QUESTIONS, j, strict=True))) for j in product(*raw.values())
    ]
    rule = read_scope(q.text)
    if rule not in LABELS:
        raise ValueError("invalid rule selection")
    return dict(
        vars(q),
        rule=rule,
        menu=winner(menu, "clarify"),
        fields=select_scope(bits),
        bits=bits,
        tokens={arm: tokens[q.key, arm] for arm in ("fields", "menu")},
        rotations=[winner([x], "clarify") for x in menu],
        binary=raw,
        assignments=assignments,
    )


def _validate_confirmation(matrix):
    """Check the actual host and callback order before reusing any outcomes."""
    for case, (_, outcomes) in zip(pairs(), matrix, strict=True):
        a, b = case["before"], case["after"]
        for selected, grant, choice in product(LABELS, GRANTS, LABELS):
            request = scope_request(case["id"], a["fingerprint"], selected)
            calls = []

            def load_pair(a=a, b=b, calls=calls):
                calls.append("load")
                return a, b

            def latest(b=b, calls=calls):
                calls.append("latest")
                return b["fingerprint"]

            try:
                result = resolve_confirmed_scope(
                    canonical(request),
                    case_id=case["id"],
                    baseline=a["fingerprint"],
                    grant=grant,
                    confirmed=choice,
                    load=load_pair,
                    latest=latest,
                )
            except WireError:
                if selected == choice or calls:
                    raise
                continue
            expected = outcomes[selected, grant][0]
            reads = ["load", "latest"] if expected["outcome"] == "answered" else []
            if result != expected or selected != choice or calls != reads:
                raise ValueError("host failed confirmation or read evidence out of order")


def _method(rows, method, cost):
    counts = Counter()
    confusion = {k: Counter() for k in LABELS}
    direct = Counter()
    confirmed = Counter()
    for row in rows:
        gold, selected = row["gold"], row[method]
        active = selected != "clarify"
        exact = gold == selected
        extra = FIELDS[selected] - FIELDS[gold]
        missing = FIELDS[gold] - FIELDS[selected]
        confusion[gold][selected] += 1
        counts.update(
            questions=1,
            exact=int(exact),
            actions=int(active),
            correct_actions=int(active and exact),
            clarify=int(not active),
            clarify_instead_of_action=int(not active and not exact),
            acted_on_ambiguity=int(active and gold == "clarify"),
            over=int(bool(extra)),
            under=int(bool(missing)),
            extra_fields=len(extra),
            missing_fields=len(missing),
            tokens=row["tokens"].get(method, 0),
            calls={"menu": 4, "fields": 6, "rule": 0}[method],
        )
        effects = cost(gold, selected)
        direct.update(effects)
        if method == "rule":
            continue
        # Use the fallible frozen reader as a stand-in, never as real user approval.
        match = row["rule"] == selected
        confirmed.update(
            matches=int(match),
            mismatches=int(not match),
            shared_clarify=int(match and not active),
            correct_action=int(match and active and exact),
            wrong_action=int(match and active and not exact),
            blocked_correct_action=int(not match and active and exact),
            blocked_wrong_action=int(not match and active and not exact),
            delivered=effects["answered"] if match else 0,
            extra_fields=effects["extra_returned_fields"] if match else 0,
            unsafe_fallback=effects["unsafe_fallback"] if match else 0,
            lost_correct_answers=effects["answered"] if not match and exact else 0,
        )
    return dict(
        counts=dict(counts),
        confusion=confusion,
        host=dict(direct),
        with_rule_confirmation=dict(confirmed) if method != "rule" else None,
    )


def _panel(rows, cost):
    paired = Counter(both=0, menu_only=0, fields_only=0, neither=0)
    groups = Counter()
    instability = Counter()
    for row in rows:
        m = row["menu"] == row["gold"]
        f = row["fields"] == row["gold"]
        paired["both" if m and f else "menu_only" if m else "fields_only" if f else "neither"] += 1
        groups[row["group"]] += int(f) - int(m)
        instability.update(
            menu=int(len(set(row["rotations"])) > 1),
            fields=int(len(set(row["assignments"])) > 1),
            reversed=int(row["assignments"][0] != row["assignments"][-1]),
            **{k: int(v[0] != v[1]) for k, v in row["binary"].items()},
        )
    methods = {m: _method(rows, m, cost) for m in METHODS}
    return dict(
        paired=dict(paired), family_delta=dict(groups), unstable=dict(instability), methods=methods
    )


def criteria(methods):
    """Fixed checks for prioritizing further testing of the per-field method."""
    m, f, r = [methods[k]["counts"] for k in METHODS]

    def wrong(k):
        return methods[k]["with_rule_confirmation"]["wrong_action"]

    return dict(
        accuracy=f["exact"] > m["exact"] and f["exact"] >= r["exact"],
        restraint=f["over"] < m["over"] and f["over"] <= r["over"],
        useful_actions=f["correct_actions"] >= max(m["correct_actions"], r["correct_actions"]),
        clarification=f["clarify_instead_of_action"]
        <= max(m["clarify_instead_of_action"], r["clarify_instead_of_action"]),
        wrong_agreements=wrong("fields") <= wrong("menu"),
        input_tokens=4 * f["tokens"] <= 5 * m["tokens"],
    )


def score(archive):
    slots, tokens = _decode(archive)
    rows = [_row(q, slots[q.key], tokens) for q in questions()]
    matrix = _host_matrix()
    _validate_confirmation(matrix)

    @cache
    def cost(gold, selected):
        return _costs(matrix, gold, selected, GRANTS)

    panels = {split: _panel([r for r in rows if r["split"] == split], cost) for split in SPLITS}
    checks = criteria(panels["heldout"]["methods"])
    return dict(
        study=archive["study"],
        model=archive["model"],
        panels=panels,
        criteria=checks,
        passes=all(checks.values()),
        rows=rows,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    report = score(load(args.archive))
    if not args.details:
        del report["rows"]
    print(canonical(report))
