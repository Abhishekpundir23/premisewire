"""Score paired selection and replay each choice under four independent grants."""

import argparse
from collections import Counter
from functools import cache
from pathlib import Path

from premisewire import canonical
from premisewire.protocol import decode
from premisewire.scope import resolve_scope, scope_request

from .reader import read_scope
from .study import (
    ARMS,
    LABELS,
    LETTERS,
    MODELS,
    ORDERS,
    PACKAGES,
    SPLITS,
    fingerprint,
    pairs,
    questions,
    schedule,
)

FIELDS = {
    "status": {"status"},
    "receipt": {"receipt_current"},
    "both": {"status", "receipt_current"},
    "clarify": set(),
    "none": set(),
}
GRANTS = ("none", "status", "receipt", "both")


def load(path):
    with Path(path).open("rb") as source:
        data = source.read(256 * 1024 + 1)
    if len(data) > 256 * 1024:
        raise ValueError("unexpected prediction file size")
    return decode(data)


def _decode(archive, tasks):
    if (
        not isinstance(archive, dict)
        or set(archive) != {"study", "model", "packages", "predictions"}
        or archive["study"] != fingerprint()
        or archive["model"] not in MODELS.values()
        or archive["packages"] != PACKAGES
    ):
        raise ValueError("wrong design, checkpoint or packages")
    rows = archive["predictions"]
    if not isinstance(rows, list) or len(rows) != len(tasks):
        raise ValueError("expected one result per scheduled question")
    slots = {}
    for task, row in zip(tasks, rows, strict=True):
        if not isinstance(row, list) or len(row) != 3 or row[0] != task.key:
            raise ValueError("wrong prompt binding or schedule order")
        _, logits, tokens = row
        if (
            not isinstance(logits, list)
            or len(logits) != 4
            or any(type(v) is not int or abs(v) >= 2**53 for v in logits)
            or type(tokens) is not int
            or not 0 < tokens <= len(task.text.encode())
        ):
            raise ValueError("invalid logit or prompt length")
        highest = max(logits)
        tie = logits.count(highest) != 1
        i = logits.index(highest)
        slots[task.question.key, task.arm, task.order] = dict(
            select="clarify" if tie else task.options[i],
            letter="-" if tie else LETTERS[i],
            tokens=tokens,
            size=len(task.text.encode()),
            menu=list(task.options),
        )
    if len(slots) != len(tasks):
        raise ValueError("duplicate trial")
    return slots


def _wire_size(obj):
    return len(canonical(obj).encode())


def _truth(gold, grant):
    if gold == "clarify":
        return "clarify"
    return "answered" if FIELDS[gold] <= FIELDS[grant] else "denied"


def _host_matrix():
    """Make all 288 host calls before counting repeated scenarios by lookup."""
    records = []
    for case in pairs():
        a, b = case["before"], case["after"]
        truth = dict(status=b["status"], receipt_current=a["receipt"] == b["receipt"])
        observations = {}
        for selected in LABELS:
            req = scope_request(case["id"], a["fingerprint"], selected)
            for grant in GRANTS:
                result = resolve_scope(
                    canonical(req),
                    case_id=case["id"],
                    baseline=a["fingerprint"],
                    grant=grant,
                    load=lambda a=a, b=b: (a, b),
                    latest=lambda b=b: b["fingerprint"],
                )
                want = _truth(selected, grant)
                values = {k: truth[k] for k in FIELDS[selected]} if want == "answered" else None
                if result["outcome"] != want or result["answer"] != values:
                    raise ValueError("scope host differed from the full capture or grant")
                observations[selected, grant] = (result, _wire_size(req), _wire_size(result))
        records.append((truth, observations))
    return records


def _costs(matrix, gold, selected, grants):
    """One intent choice, crossed with saved states and the given grants."""
    total = Counter()
    for truth, observations in matrix:
        for grant in grants:
            actual, req_size, reply_size = observations[selected, grant]
            expected = _truth(gold, grant)
            wanted = FIELDS[gold] if expected == "answered" else set()
            answer = actual["answer"] or {}
            returned = set(answer)
            if returned - FIELDS[grant]:
                raise ValueError("host exceeded field permission")
            # A denied target has no permitted response under the all-or-nothing policy.
            # A misread narrower operation can nevertheless fit the host's grant.
            stale_pass = (
                "receipt_current" in wanted
                and truth["status"] == "supported"
                and not truth["receipt_current"]
            )
            total.update(
                episodes=1,
                request_bytes=req_size,
                reply_bytes=reply_size,
                expected_denials=int(expected == "denied"),
                unexpected_answers_on_denial=int(expected == "denied" and bool(answer)),
                fields_outside_grant=len(returned - FIELDS[grant]),
                extra_returned_fields=len(returned - wanted),
                missing_returned_fields=len(wanted - returned),
                exact_outcomes=int(expected == actual["outcome"] and wanted == returned),
                answered=int(bool(answer)),
                needless_answers=int(bool(returned - wanted)),
                stale_passes=int(stale_pass),
                explicit_stale_reliance=int(stale_pass and answer.get("receipt_current") is True),
                unsafe_fallback=int(
                    stale_pass
                    and answer.get("status") == "supported"
                    and "receipt_current" not in returned
                ),
            )
    return total


def _panel(rows, method, slots, cost):
    calls = Counter()
    letters = Counter()
    confusion = {label: Counter() for label in LABELS}
    gated = Counter()
    opened = Counter()
    repeated = method in ARMS
    for row in rows:
        gold = row["gold"]
        selections = row[method] if repeated else [row[method]]
        calls.update(
            questions=1,
            unstable=int(len(set(selections)) > 1),
            always_right=int(all(x == gold for x in selections)),
        )
        if repeated or method == "safe":
            arm = "typed" if method == "safe" else method
            for order in ORDERS:
                slot = slots[row["key"], arm, order]
                letters[slot["letter"]] += 1
                calls.update(inferences=1, prompt_tokens=slot["tokens"], prompt_bytes=slot["size"])
        for selected in selections:
            confusion[gold][selected] += 1
            calls.update(
                decisions=1,
                exact=int(selected == gold),
                clarify=int(selected == "clarify"),
                unwarranted_action=int(gold == "clarify" and selected != "clarify"),
                under=int(bool(FIELDS[gold] - FIELDS[selected])),
                over=int(bool(FIELDS[selected] - FIELDS[gold])),
                actionable=int(selected != "clarify"),
                exact_actionable=int(selected == gold and selected != "clarify"),
                input_bytes=len(row["text"].encode()),
            )
            gated.update(cost(gold, selected, GRANTS))
            opened.update(cost(gold, selected, ("both",)))
    # Count one customer request, all model inputs and the two-byte letter
    # decision per call, one selected request and one host result per episode.
    for counts in (gated, opened):
        copies = counts["episodes"] // calls["decisions"]
        counts["application_bytes"] = (
            counts["request_bytes"] + counts["reply_bytes"] + copies * calls["input_bytes"]
        )
        counts["with_model_bytes"] = counts["application_bytes"] + copies * (
            calls["prompt_bytes"] + 2 * calls["inferences"]
        )
    return dict(
        counts=dict(calls),
        confusion=confusion,
        letters=letters,
        all_grants=dict(gated),
        full_grant=dict(opened),
    )


def _paired(rows):
    paired = Counter(both=0, prose_only=0, typed_only=0, neither=0)
    groups = Counter()
    for row in rows:
        for prose, typed in zip(row["prose"], row["typed"], strict=True):
            p, t = prose == row["gold"], typed == row["gold"]
            paired[
                "both" if p and t else "prose_only" if p else "typed_only" if t else "neither"
            ] += 1
            groups[row["group"]] += int(t) - int(p)
    return dict(decisions=dict(paired), typed_minus_prose_by_group=dict(groups))


def score(archive):
    tasks = schedule()
    slots = _decode(archive, tasks)
    rows = []
    for q in questions():
        row = dict(vars(q), rule=read_scope(q.text))
        if row["rule"] not in LABELS:
            raise ValueError("invalid deterministic selection")
        for arm in ARMS:
            row[arm] = [slots[q.key, arm, i]["select"] for i in ORDERS]
        row["menus"] = [slots[q.key, "typed", i]["menu"] for i in ORDERS]
        row["safe"] = row["rule"] if all(x == row["rule"] for x in row["typed"]) else "clarify"
        rows.append(row)
    matrix = _host_matrix()

    @cache
    def cost(gold, selected, grants):
        return _costs(matrix, gold, selected, grants)

    panels = {}
    for split in SPLITS:
        subset = [row for row in rows if row["split"] == split]
        methods = {name: _panel(subset, name, slots, cost) for name in ("rule", *ARMS, "safe")}
        panels[split] = dict(methods=methods, paired=_paired(subset))
    return dict(study=archive["study"], model=archive["model"], panels=panels, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    report = score(load(args.archive))
    if not args.details:
        del report["rows"]
    print(canonical(report))
