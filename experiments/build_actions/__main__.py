"""Check every rotated action menu and letter against Python and Node."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
from subprocess import run

import premisewire as pw

from ..build_explanation.cases import stamp
from ..build_reopen.__main__ import expected, inputs, raw
from ..build_reopen.policies import Host
from ..journal.schedules import reject, require
from .cases import FROZEN, cases

ACTIONS = ["keep", "replace", "first", "plan", "hold", "read"]
LETTERS = "ABCDEF"


def reference(case, trial, rotation):
    """Derive the expected packet from the saved scenario and scheduled reads."""
    saved = case["old"]["answer"]["updated"]
    first, second = trial["first"], trial["current"]
    latest = second or first
    return dict(
        format="premisewire/build-action-menu/1",
        refresh=stamp(expected(case["bookmark"], trial)),
        facts=dict(
            jobs=len(case["host"]["required"]),
            verdict=saved["verdict"],
            saved=saved["evidence"],
            status=trial["status"],
            first=first and first["answer"],
            second=second and second["answer"],
            evidence=latest and latest["updated"]["evidence"],
        ),
        options=ACTIONS[rotation:] + ACTIONS[:rotation],
    )


def renew(trial):
    """Keep the two authority samples distinct even if originally aliased."""

    def advance(pair):
        first = pair["first"]
        return dict(pair, first=dict(first, generation=first["generation"] + 1))

    return dict(trial, opening=advance(trial["opening"]), closing=advance(trial["closing"]))


def exercise(item, rotation, totals):
    case, trial, gold = item["case"], item["trial"], item["gold"]
    args = inputs(case)
    kwargs = dict(expected=case["host"], bookmark=case["bookmark"], rotation=rotation)

    def call(schedule, function, *prefix, refused=False, blocked=False):
        host = Host(schedule)
        if refused:
            value = reject(function, *prefix, *args, **kwargs, **host.callbacks())
        else:
            value = function(*prefix, *args, **kwargs, **host.callbacks())
        reads = "" if blocked else schedule["reads"]
        require(host.reads == reads, f"{item['name']} {function.__name__}: {host.reads} != {reads}")
        return value

    menu = reference(case, trial, rotation)
    packet = raw(call(trial, pw.build_action_menu))
    require(packet == raw(menu), "wrong menu")
    require(raw(call(trial, pw.verify_build_action_menu, packet)) == packet, "wrong verification")
    decision = raw(call(trial, pw.recommend_build_action, packet))
    wanted = dict(format="premisewire/build-action/1", menu=stamp(menu), action=gold)
    require(decision == raw(wanted), "wrong recommendation")
    totals.update(verified=1, recommended=1, menu_bytes=len(packet), decision_bytes=len(decision))

    for letter, action in zip(LETTERS, menu["options"], strict=True):
        totals["proposals"] += 1
        if action == gold:
            accepted = call(trial, pw.check_build_action, packet, letter)
            require(raw(accepted) == decision, "accepted proposal differs from recommendation")
            totals["accepted"] += 1
        else:
            blocked = action == "read"
            call(trial, pw.check_build_action, packet, letter, refused=True, blocked=blocked)
            totals.update(rejected=1, read_rejected=int(blocked))
    call(trial, pw.check_build_action, packet, None, refused=True, blocked=True)
    totals["null_rejected"] += 1

    # A new approval can leave the visible review and the gold letter intact.
    # Replay must still fail on the previous approval's exact menu bytes.
    renewed = renew(trial)
    fresh = call(renewed, pw.build_action_menu)
    require(raw(fresh) == raw(reference(case, renewed, rotation)), "wrong renewed menu")
    require(fresh["facts"] == menu["facts"] and fresh["refresh"] != menu["refresh"], "renewal")
    correct = LETTERS[menu["options"].index(gold)]
    call(renewed, pw.check_build_action, packet, correct, refused=True)
    totals["stale_rejected"] += 1
    return packet, decision


def replay(fixtures):
    menus, decisions = sha256(), sha256()
    totals = Counter(cases=len(fixtures))
    for item in fixtures:
        for rotation in range(len(ACTIONS)):
            packet, decision = exercise(item, rotation, totals)
            menus.update(packet + b"\n")
            decisions.update(decision + b"\n")
    return dict(totals, menu_digest=menus.hexdigest(), decision_digest=decisions.hexdigest())


def crosscheck(fixtures):
    original = raw(fixtures)
    summary = replay(fixtures)
    require(raw(fixtures) == original, "changed fixture")
    peer = run(
        ["node", Path(__file__).with_name("peer.mjs")],
        input=original,
        capture_output=True,
        timeout=240,
    )
    require(peer.returncode == 0, peer.stderr[:1200].decode(errors="replace"))
    require(peer.stdout == raw(summary) + b"\n", "peer counts or canonical packets differ")
    return summary


def study():
    fixtures = list(cases())
    require(stamp(fixtures) == FROZEN, "unexpected inputs")
    return dict(inputs=FROZEN, **crosscheck(fixtures))


if __name__ == "__main__":
    print(pw.canonical(study()))
