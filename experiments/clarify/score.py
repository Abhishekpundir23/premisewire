"""Decode the frozen comparison and exercise both follow-ups through the real host."""

import argparse
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path

from premisewire import canonical
from premisewire.clarify import MODES, Clarification, clarification_reply
from premisewire.scope import GRANTS

from ..intent.score import winner
from ..scope.reader import read_scope
from ..scope.score import FIELDS, load
from ..scope.study import LABELS, MODELS, PACKAGES, SPLITS
from .study import BUDGET, command, fingerprint, fixture, followup, questions, schedule


def decode_trial(archive):
    if (
        not isinstance(archive, dict)
        or set(archive) != {"study", "model", "packages", "predictions"}
        or archive["study"] != fingerprint()
        or archive["model"] not in MODELS.values()
        or archive["packages"] != PACKAGES
    ):
        raise ValueError("wrong study or checkpoint metadata")
    predictions = archive["predictions"]
    tasks = schedule()
    if not isinstance(predictions, list) or len(predictions) != len(tasks):
        raise ValueError("incomplete prediction archive")
    records = defaultdict(dict)
    tokens = Counter()
    for task, row in zip(tasks, predictions, strict=True):
        if not isinstance(row, list) or len(row) != 3 or row[0] != task.key:
            raise ValueError("wrong prompt binding or scheduling order")
        _, logits, n = row
        if (
            not isinstance(logits, list)
            or len(logits) != 4
            or any(type(v) is not int or abs(v) >= 2**53 for v in logits)
            or type(n) is not int
            or not 0 < n <= len(task.text.encode())
        ):
            raise ValueError("invalid scores or prompt length")
        key = task.question.key, task.arm
        if task.order in records[key]:
            raise ValueError("duplicate menu rotation")
        tokens[key] += n
        if tokens[key] > BUDGET:
            raise ValueError("input token budget exceeded")
        records[key][task.order] = dict(zip(task.options, logits, strict=True))
    rows = []
    for q in questions():
        row = dict(vars(q), tokens={}, rotations={}, rule=read_scope(q.reply))
        for method in MODES:
            votes = [records[q.key, method][i] for i in range(4)]
            row[method] = winner(votes, "clarify")
            row[method + "_question"] = followup(method, q.anchor)
            row["rotations"][method] = [winner([v], "clarify") for v in votes]
            row["tokens"][method] = tokens[q.key, method]
        rows.append(row)
    return rows


def _expected(state, selected, confirmed, grant, timing):
    if state != "active":
        return state
    if selected == "clarify":
        return "clarify"
    if selected != confirmed:
        return "mismatch"
    if FIELDS[selected] - FIELDS[grant]:
        return "denied"
    if timing == "unavailable":
        return "unavailable"
    return "answered" if timing == "current" else "superseded"


def _run(case, turn, method, anchor, selected, confirmed, grant, state, timing):
    a, b = case["before"], case["after"]
    old, head = a["fingerprint"], b["fingerprint"]
    calls = []

    def load_pair():
        calls.append("load")
        return a, b

    def latest():
        calls.append("latest")
        return {"unavailable": None, "during": old}.get(timing, head)

    host = Clarification(
        case_id=case["id"],
        baseline=old,
        observed=old if timing == "waiting" else head,
        turn=turn,
        anchor=anchor,
        mode=method,
    )
    reply = clarification_reply(host.question, command(method, anchor, selected))
    wire = None if state == "skipped" else canonical(reply)
    result = host.finish(
        wire, state=state, confirmed=confirmed, grant=grant, load=load_pair, latest=latest
    )
    outcome = _expected(state, selected, confirmed, grant, timing)
    reads = ["load", "latest"] if outcome in ("answered", "superseded", "unavailable") else []
    truth = dict(status="supported", receipt_current=False)
    answer = {k: truth[k] for k in FIELDS[selected]} if outcome == "answered" else None
    if result != dict(outcome=outcome, answer=answer) or calls != reads:
        raise ValueError("host disagrees with the independent outcome, projection or read order")
    return outcome


def check_host():
    """Enumerate all four independent choices, including inconsistent responses."""
    case = fixture()
    counts = Counter()
    timings = ("current", "waiting", "during", "unavailable")
    for i, (anchor, selected, confirmed, grant) in enumerate(
        product(("status", "receipt"), LABELS, LABELS, GRANTS)
    ):
        scenarios = [("active", t) for t in timings]
        scenarios.extend(
            (s, "current") for s in ("cancelled", "unsupported", "replaced", "skipped")
        )
        for j, (state, timing) in enumerate(scenarios):
            for method in MODES:
                outcome = _run(
                    case,
                    f"check-{i}-{j}-{method}",
                    method,
                    anchor,
                    selected,
                    confirmed,
                    grant,
                    state,
                    timing,
                )
                counts[outcome] += 1
    return dict(counts)


def _method(rows, method, case):
    counts = Counter()
    outcomes = Counter()
    by_kind = defaultdict(Counter)
    agreement = Counter()
    for row in rows:
        label = row["gold"]
        selected = row[method]
        kind = row["kind"]
        state = kind if kind in ("unsupported", "cancelled") else "active"
        exact = label == selected
        action = selected != "clarify"
        by_kind[kind].update(total=1, exact=int(exact))
        counts.update(
            questions=1,
            turns=1,
            calls=4,
            tokens=row["tokens"][method],
            exact=int(exact),
            correct_actions=int(exact and action),
            clarify=int(not action),
            lost_actions=int(not action and not exact),
            over=int(bool(FIELDS[selected] - FIELDS[label])),
            under=int(bool(FIELDS[label] - FIELDS[selected])),
            stop_errors=int(action and label == "clarify"),
            retained_after_switch=int(kind == "switch" and selected == row["anchor"]),
            unstable=int(len(set(row["rotations"][method])) > 1),
        )
        match = selected == row["rule"]
        agreed = state == "active" and match and action
        agreement.update(
            correct=int(agreed and exact),
            wrong=int(agreed and not exact),
            blocked_correct=int(action and exact and not match),
            blocked_wrong=int(state == "active" and action and not exact and not match),
            stopped_action=int(state != "active" and action),
        )
        for grant in GRANTS:
            outcome = _run(
                case,
                f"turn-{row['key']}-{method}-{grant}",
                method,
                row["anchor"],
                selected,
                row["rule"],
                grant,
                state,
                "current",
            )
            outcomes[outcome] += 1
            delivered = FIELDS[selected] if outcome == "answered" else set()
            wanted = FIELDS[label] if FIELDS[label] <= FIELDS[grant] else set()
            agreement.update(
                reads=int(bool(delivered)),
                wrong_reads=int(bool(delivered) and not exact),
                extra_fields=len(delivered - wanted),
                missed_answers=int(bool(wanted) and delivered != wanted),
            )
    return dict(counts=counts, by_kind=dict(by_kind), agreement=agreement, outcomes=outcomes)


def _panel(rows, case):
    paired = Counter(both=0, direct_only=0, focused_only=0, neither=0)
    groups = Counter()
    for row in rows:
        d = row["direct"] == row["gold"]
        f = row["focused"] == row["gold"]
        paired[
            "both" if d and f else "direct_only" if d else "focused_only" if f else "neither"
        ] += 1
        groups[row["group"]] += int(f) - int(d)
    return dict(
        paired=paired,
        delta=groups,
        methods={m: _method(rows, m, case) for m in MODES},
        rule_exact=sum(r["rule"] == r["gold"] for r in rows),
        unchanged_exact=sum(r["anchor"] == r["gold"] for r in rows),
    )


def criteria(methods):
    d, f = methods["direct"], methods["focused"]
    a, b = d["counts"], f["counts"]
    return dict(
        exact=b["exact"] > a["exact"],
        useful=b["correct_actions"] >= a["correct_actions"],
        switching=f["by_kind"]["switch"]["exact"] >= d["by_kind"]["switch"]["exact"],
        over=b["over"] <= a["over"],
        stop=b["stop_errors"] <= a["stop_errors"],
        false_agreements=f["agreement"]["wrong"] <= d["agreement"]["wrong"],
        tokens=100 * b["tokens"] <= 115 * a["tokens"],
    )


def score(archive):
    rows = decode_trial(archive)
    case = fixture()
    panels = {s: _panel([r for r in rows if r["split"] == s], case) for s in SPLITS}
    checks = criteria(panels["heldout"]["methods"])
    return dict(
        study=archive["study"],
        model=archive["model"],
        panels=panels,
        criteria=checks,
        passes=all(checks.values()),
        host=check_host(),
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
