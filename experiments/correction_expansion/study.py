"""Replay each conversation with chronological replacement and local expansion."""

from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from subprocess import run

import premisewire as pw
from premisewire.protocol import _Log, decode

from ..correction_choices import study as previous
from ..journal.schedules import reject, require

ROOT = Path(__file__).parent


def wire(value):
    return pw.canonical(value).encode()


def fingerprint():
    package = Path(pw.__file__).parent
    node = ROOT.parents[1] / "integrations/node"
    files = [ROOT / name for name in ("PLAN.md", "study.py", "cases.json", "peer.mjs")]
    for name in ("target", "choices", "expansion"):
        files.extend([package / f"correction_{name}.py", node / f"correction-{name}.mjs"])
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in files}
    hashes["previous"] = sha256(Path(previous.__file__).read_bytes()).hexdigest()
    return sha256(wire(hashes)).hexdigest()


def compile_case(case):
    writer = case["writer"]
    rows = case["history"]
    sources = {
        agent: tuple(
            sorted({v.removeprefix("!") for a, v, _ in rows if a == agent and ":" not in v})
        )
        for agent in {row[0] for row in rows}
    }
    policy = pw.Policy("clarify", sources, ())
    log = _Log(policy)
    events = [log.issue(a, "retract" if ":" in v else "assert", v, e) for a, v, e in rows]

    def journal():
        cuts = [dict(kind="commit", events=[e.id]) for e in events]
        return pw.Journal(policy, "review", events, boundaries=cuts)

    before = journal()
    retired = [e.value for e in events if e.kind == "retract" and e.agent == writer]
    eligible = {
        e.id: e for e in events if e.agent == writer and e.kind == "assert" and e.id not in retired
    }
    require(case["gold"] is None or case["gold"] in eligible, "ineligible label")
    old = next(iter(eligible.values()))
    foreign = next(e.id for e in events if e.agent != writer and e.kind == "assert")
    events.append(log.issue(writer, "retract", old.id, "The original result was obsolete."))
    opposite = old.value[1:] if old.value.startswith("!") else "!" + old.value
    events.append(log.issue(writer, "assert", opposite, "The corrected result is the opposite."))
    return previous.Trial(
        case["name"],
        case["family"],
        policy,
        before,
        journal(),
        writer,
        case["request"],
        case["gold"],
        eligible,
        foreign,
        retired[0],
    )


def trials():
    cases = [compile_case(c) for c in decode((ROOT / "cases.json").read_bytes())]
    balance = Counter((len(t.eligible), t.gold is None) for t in cases)
    require(len({t.name for t in cases}) == len(cases) == 32, "expected unique histories")
    require(
        balance == {(n, flag): 2 if flag else 6 for n in (3, 5, 8, 12) for flag in (True, False)},
        "unexpected label balance",
    )
    return cases


def access(t):
    return dict(writer=t.writer, latest=lambda: t.grant(t.before))


def fixture(t):
    opts = access(t)
    short = pw.correction_choices(t.before, t.request, view="short", **opts)
    menu = wire(short)
    more = wire(
        pw.answer_correction_choices(menu, t.before, t.request, "all", view="short", **opts)
    )
    inputs = menu, more, t.before, t.request
    local = pw.expand_correction_choices(*inputs, **opts)
    first = short["choices"]
    expected = first + [key for key in t.eligible if key not in first]
    require(
        len(first) == 2
        and set(first) <= t.eligible.keys()
        and len(expected) == len(t.eligible)
        and local["choices"] == expected,
        "lost, duplicated or moved claim",
    )
    display = wire(local)
    answers = []
    for selection in [*expected, None]:
        reply = pw.answer_expanded_choices(display, *inputs, selection, **opts)
        require(reply["selection"] == selection, "changed selection")
        answers.append(dict(selection=selection, reply=pw.canonical(reply)))
    return dict(
        policy=asdict(t.policy),
        receiver=t.before.receiver,
        pin=t.before.pin,
        update=t.before.update().hex(),
        writer=t.writer,
        request=t.request,
        afterPin=t.after.pin,
        afterUpdate=t.after.update().hex(),
        menu=menu.decode(),
        more=more.decode(),
        display=display.decode(),
        answers=answers,
        invalid=[t.foreign, t.withdrawn, f"{t.writer}:2048", "all"],
    )


def peer(fixtures):
    proc = run(["node", ROOT / "peer.mjs"], input=wire(fixtures), capture_output=True, timeout=75)
    require(proc.returncode == 0, proc.stderr[:1600].decode(errors="replace"))
    return decode(proc.stdout)


def verify(t, f, response, checks):
    expected = dict(display=f["display"], replies=[e["reply"] for e in f["answers"]])
    require(response == expected, "different peer display or replies")
    menu, more, display = (f[key].encode() for key in ("menu", "more", "display"))
    local = decode(display)
    first, second, *tail = local["choices"]
    opts = access(t)
    inputs = menu, more, t.before, t.request
    swapped = wire(dict(local, choices=[second, first, *tail]))
    reject(pw.answer_expanded_choices, swapped, *inputs, None, **opts)
    checks["reordered_displays"] += 1
    for bad in f["invalid"]:
        reject(pw.answer_expanded_choices, display, *inputs, bad, **opts)
        checks["invalid_selections"] += 1
    stale = [
        (t.before, lambda: None),
        (t.before, lambda: t.grant(t.before, 2)),
        (t.after, lambda: t.grant(t.after)),
    ]
    for journal, latest in stale:
        reject(
            pw.expand_correction_choices,
            menu,
            more,
            journal,
            t.request,
            writer=t.writer,
            latest=latest,
        )
        checks["stale_expansions"] += 1
    for original, reply in zip(f["answers"], response["replies"], strict=True):
        raw = reply.encode()
        selection = original["selection"]
        args = display, *inputs, selection
        require(
            wire(pw.verify_expanded_choice(raw, *args, **opts)) == raw, "different verification"
        )
        checks["replies"] += 1
        if selection is not None and selection != next(iter(t.eligible)):
            checks["still_active"] += 1
        swap = first if selection is None else None
        reject(pw.verify_expanded_choice, raw, display, *inputs, swap, **opts)
        checks["substitutions"] += 1
        reject(pw.verify_expanded_choice, more, *args, **opts)
        reject(pw.expand_correction_choices, menu, raw, t.before, t.request, **opts)
        checks["wrong_stage"] += 2
        for journal, latest in stale:
            changed = dict(opts, latest=latest)
            old = display, menu, more, journal, t.request, selection
            reject(pw.answer_expanded_choices, *old, **changed)
            reject(pw.verify_expanded_choice, raw, *old, **changed)
            checks["stale_answers"] += 1
            checks["stale_verifications"] += 1


def regular_reply(t, menu, selection):
    opts = t.options(menu["view"])
    args = wire(menu), t.before, t.request, selection
    raw = wire(pw.answer_correction_choices(*args, **opts))
    require(wire(pw.verify_correction_choice(raw, *args, **opts)) == raw, "unverified baseline")
    return raw


def movement(first, final):
    distances = [abs(final.index(key) - i) for i, key in enumerate(first)]
    return sum(bool(d) for d in distances), sum(distances)


def measure(t, f, *, force=False):
    full = pw.correction_choices(t.before, t.request, **t.options("all"))
    require(full["choices"] == list(t.eligible) and not full["more"], "different full list")
    short = decode(f["menu"].encode())
    first = short["choices"]
    display = f["display"].encode()
    final = decode(display)["choices"]
    short_bytes = len(wire(short))
    full_bytes = len(wire(full))
    reply_bytes = len(regular_reply(t, full, t.gold))
    full_words = previous.words(t, full)
    opening_words = previous.words(t, short)
    expand = force or t.gold not in first
    if expand:
        base = short_bytes + len(f["more"].encode())
        reread = opening_words + full_words
        repeated = opening_words - len("Show all None of these".split())
        appended = previous.words(t, dict(choices=final[len(first) :], more=False))
        new_reply = next(a["reply"] for a in f["answers"] if a["selection"] == t.gold)
        moved, distance = movement(first, full["choices"])
        kept_moved, kept_distance = movement(first, final)
        repeated_ids = set(first).intersection(final[len(first) :])
        replace = base + full_bytes + reply_bytes
        local_replace = base + reply_bytes
        append = base + len(new_reply.encode())
    else:
        replace = local_replace = append = short_bytes + len(regular_reply(t, short, t.gold))
        reread = opening_words
        repeated = appended = moved = distance = kept_moved = kept_distance = 0
        repeated_ids = set()
    return dict(
        cases=1,
        clear=int(t.gold is not None),
        followups=int(expand),
        replace_reinserted=len(first) if expand else 0,
        append_reinserted=len(repeated_ids),
        repeated_words=repeated,
        replace_moved=moved,
        replace_distance=distance,
        append_moved=kept_moved,
        append_distance=kept_distance,
        full_first_words=full_words,
        replace_words=reread,
        append_words=opening_words + appended,
        full_first_bytes=full_bytes + reply_bytes,
        replace_bytes=replace,
        local_replace_bytes=local_replace,
        append_bytes=append,
        local_display_bytes=len(display) if expand else 0,
    )


def study():
    frozen = fingerprint()
    cases = trials()
    fixtures = [fixture(t) for t in cases]
    responses = peer(fixtures)
    checks, totals, stress = Counter(), Counter(), Counter()
    sizes = {}
    for t, f, response in zip(cases, fixtures, responses, strict=True):
        verify(t, f, response, checks)
        counts = measure(t, f)
        totals.update(counts)
        sizes.setdefault(str(len(t.eligible)), Counter()).update(counts)
        stress.update(measure(t, f, force=True))
    # Both short paths use the same opening and expansion decision.
    passes = (
        not stress["append_reinserted"]
        and not stress["append_moved"]
        and 10 * totals["append_bytes"] <= 9 * totals["replace_bytes"]
    )
    require(frozen == fingerprint(), "study changed during replay")
    return dict(
        study=frozen,
        totals=totals,
        sizes=sizes,
        forced=stress,
        per_reader=checks,
        meets_screen=passes,
    )
